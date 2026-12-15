#pragma once

#include "ticktangle/paced_replay.hpp"

namespace ticktangle::detail {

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
                                   Wait wait_until, ReadClock read_clock, RingFor ring_for) {
    for (std::size_t index = 0; index < jobs.size(); ++index) {
        if (index == timings.size()) {
            return {index, index, PacedReplayFailure{PacedReplayFailureReason::timestamp_capacity, index}};
        }
        const auto& job = jobs[index];
        if (!wait_until(job.due_offset_ns)) {
            return {index, index, std::nullopt}; // The worker records its own failure.
        }
        auto& timing = timings[index];
        timing.attempt_ns = read_clock();
        timing.due_ns = job.due_offset_ns;
        auto& ring = ring_for(job.worker);
        timing.before_publish_ns = read_clock();
        if (!ring.try_push(index)) {
            return {index, index + 1, PacedReplayFailure{PacedReplayFailureReason::ring_full, index}};
        }
    }
    return {jobs.size(), jobs.size(), std::nullopt};
}

inline std::optional<PacedReplayFailure> audit_dispatch_timings(std::span<const NativeReplayJob> jobs,
                                                                std::span<const NativeDispatchTiming> timings,
                                                                std::size_t published_jobs) {
    std::uint64_t last_attempt_end = 0;
    for (std::size_t index = 0; index < timings.size(); ++index) {
        const auto& timing = timings[index];
        if (index >= jobs.size() || timing.due_ns != jobs[index].due_offset_ns || timing.attempt_ns < timing.due_ns ||
            timing.attempt_ns < last_attempt_end || timing.before_publish_ns < timing.attempt_ns) {
            return PacedReplayFailure{PacedReplayFailureReason::invalid_timestamp, index};
        }
        last_attempt_end = timing.before_publish_ns;
        if (index < published_jobs) {
            if (!timing.worker_start_ns || !timing.worker_finish_ns) {
                return PacedReplayFailure{PacedReplayFailureReason::missing_completion, index};
            }
            if (*timing.worker_start_ns < timing.before_publish_ns ||
                *timing.worker_finish_ns < *timing.worker_start_ns) {
                return PacedReplayFailure{PacedReplayFailureReason::invalid_timestamp, index};
            }
        } else if (timing.worker_start_ns || timing.worker_finish_ns) {
            return PacedReplayFailure{PacedReplayFailureReason::invalid_timestamp, index};
        }
    }
    if (timings.size() < published_jobs) {
        return PacedReplayFailure{PacedReplayFailureReason::missing_completion, timings.size()};
    }
    return std::nullopt;
}

} // namespace ticktangle::detail
