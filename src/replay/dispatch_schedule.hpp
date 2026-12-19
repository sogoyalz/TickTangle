#pragma once

#include "ticktangle/paced_replay.hpp"
#include <array>
#include <bit>
#include <unordered_map>
#include <limits>

namespace ticktangle::detail {

// Store one prefix count and one selection bitmap per 64 input jobs.
// The prefix is the number of selected ordinals in earlier blocks.
struct ProbeBlock {
    static constexpr std::size_t width = 64;
    std::size_t prefix = 0;
    std::uint64_t mask = 0;

    static constexpr std::size_t count(std::size_t jobs) noexcept {
        return jobs / width + (jobs % width != 0);
    }

    static constexpr std::uint64_t bit(std::size_t index) noexcept {
        return std::uint64_t{1} << (index % width);
    }
};

struct ProbePlan {
    static constexpr auto skip = std::numeric_limits<std::size_t>::max();
    NativeTrialOptions options{};
    std::span<const ProbeBlock> blocks{};

    bool covers(std::size_t jobs) const noexcept {
        return options.probe_stride <= 1 || blocks.size() == ProbeBlock::count(jobs);
    }

    bool selected(std::size_t index) const noexcept {
        if (options.probe_stride <= 1) return options.probe_stride == 1;
        return (blocks[index / ProbeBlock::width].mask & ProbeBlock::bit(index)) != 0;
    }

    std::size_t slot(std::size_t index) const noexcept {
        if (!selected(index)) return skip;
        if (options.probe_stride == 1) return index;
        const auto& block = blocks[index / ProbeBlock::width];
        const auto preceding = block.mask & (ProbeBlock::bit(index) - 1);
        return block.prefix + static_cast<std::size_t>(std::popcount(preceding));
    }
};

struct DispatchProgress {
    std::size_t published_jobs;
    std::size_t attempted_jobs;
    std::optional<PacedReplayFailure> failure;
};

// The waits are absolute offsets from the trial origin. Neither a late
// attempt nor time spent publishing can change any following offset.
template <typename Wait, typename ReadClock, typename RingFor>
DispatchProgress dispatch_schedule(std::span<const NativeReplayJob> jobs,
                                   std::span<NativeDispatchTiming> timings,
                                   Wait wait_until, ReadClock read_clock, RingFor ring_for,
                                   ProbePlan plan = {}) {
    if (!plan.covers(jobs.size())) {
        return {0, 0, PacedReplayFailure{PacedReplayFailureReason::timestamp_capacity, 0}};
    }
    for (std::size_t index = 0; index < jobs.size(); ++index) {
        const auto slot = plan.slot(index);
        if (slot != ProbePlan::skip && slot >= timings.size()) {
            return {index, index, PacedReplayFailure{PacedReplayFailureReason::timestamp_capacity, index}};
        }
        const auto& job = jobs[index];
        const auto due = plan.options.paced ? job.due_offset_ns : 0;
        if (!wait_until(due)) {
            return {index, index, std::nullopt}; // The worker records its own failure.
        }
        if (slot != ProbePlan::skip) {
            timings[slot].attempt_ns = read_clock();
            timings[slot].due_ns = due;
        }
        auto& ring = ring_for(job.worker);
        if (slot != ProbePlan::skip) timings[slot].before_publish_ns = read_clock();
        if (!ring.try_push(index)) {
            return {index, index + 1, PacedReplayFailure{PacedReplayFailureReason::ring_full, index}};
        }
    }
    return {jobs.size(), jobs.size(), std::nullopt};
}

inline std::optional<PacedReplayFailure> audit_dispatch_timings(std::span<const NativeReplayJob> jobs,
                                                                std::span<const NativeDispatchTiming> timings,
                                                                std::size_t published_jobs,
                                                                std::size_t worker_count = std::numeric_limits<std::size_t>::max(),
                                                                ProbePlan plan = {}) {
    // Keep common worker IDs allocation-free. The validator also accepts
    // sparse IDs, so never size an allocation from the caller's upper bound.
    std::array<std::uint64_t, 64> ready{};
    std::unordered_map<std::size_t, std::uint64_t> sparse;
    if (!plan.covers(jobs.size()) ||
        (timings.size() > published_jobs && timings.size() - published_jobs > 1)) {
        return PacedReplayFailure{PacedReplayFailureReason::invalid_timestamp, published_jobs};
    }
    std::uint64_t last_attempt_end = 0;
    std::size_t used = 0;
    for (std::size_t index = 0; index < published_jobs || used < timings.size(); ++index) {
        if (index >= jobs.size() || index > published_jobs) {
            return PacedReplayFailure{PacedReplayFailureReason::invalid_timestamp, index};
        }
        if (jobs[index].worker >= worker_count || !jobs[index].ordinal ||
            (index && (jobs[index].ordinal <= jobs[index - 1].ordinal ||
                       jobs[index].due_offset_ns < jobs[index - 1].due_offset_ns))) {
            return PacedReplayFailure{PacedReplayFailureReason::invalid_timestamp, index};
        }
        const auto slot = plan.slot(index);
        if (plan.options.probe_stride > 1 &&
            ((slot == ProbePlan::skip) != (jobs[index].ordinal % plan.options.probe_stride != 0))) {
            return PacedReplayFailure{PacedReplayFailureReason::missing_completion, index};
        }
        if (slot == ProbePlan::skip) continue;
        if (slot != used || slot >= timings.size()) {
            return PacedReplayFailure{PacedReplayFailureReason::missing_completion, index};
        }
        const auto& timing = timings[used++];
        if (timing.due_ns != (plan.options.paced ? jobs[index].due_offset_ns : 0) || timing.attempt_ns < timing.due_ns ||
            timing.attempt_ns < last_attempt_end || timing.before_publish_ns < timing.attempt_ns) {
            return PacedReplayFailure{PacedReplayFailureReason::invalid_timestamp, index};
        }
        last_attempt_end = timing.before_publish_ns;
        if (index < published_jobs) {
            if (!timing.worker_start_ns || !timing.worker_finish_ns) {
                return PacedReplayFailure{PacedReplayFailureReason::missing_completion, index};
            }
            const auto worker = jobs[index].worker;
            auto& finish = worker < ready.size() ? ready[worker] : sparse[worker];
            if (*timing.worker_start_ns < finish || *timing.worker_start_ns < timing.before_publish_ns ||
                *timing.worker_finish_ns < *timing.worker_start_ns) {
                return PacedReplayFailure{PacedReplayFailureReason::invalid_timestamp, index};
            }
            finish = *timing.worker_finish_ns;
        } else if (timing.worker_start_ns || timing.worker_finish_ns) {
            return PacedReplayFailure{PacedReplayFailureReason::invalid_timestamp, index};
        }
    }
    return std::nullopt;
}

} // namespace ticktangle::detail
