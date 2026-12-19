#pragma once

#include "ticktangle/native_replay_window.hpp"

#include <exception>
#include <optional>

namespace ticktangle {

struct NativeDispatchTiming {
    // All timestamps are nanoseconds from the same trial origin.
    std::uint64_t due_ns;
    std::uint64_t attempt_ns;
    std::uint64_t before_publish_ns;
    std::optional<std::uint64_t> worker_start_ns;
    std::optional<std::uint64_t> worker_finish_ns;
};

enum class PacedReplayFailureReason {
    ring_full,
    timestamp_capacity,
    worker_error,
    missing_completion,
    invalid_timestamp,
};

struct PacedReplayFailure {
    PacedReplayFailureReason reason;
    std::optional<std::size_t> job_index;
    std::exception_ptr worker_error{};
};

struct NativeTrialOptions {
    // 0 disables per-job timestamps. Otherwise select ordinal % stride == 0.
    std::size_t probe_stride = 1;
    bool paced = true;
    bool null_consumer = false;
};

// Optional development measurements. Durations partition setup through
// validation. Payload bytes count vector capacity, excluding allocator metadata.
struct ReplayProfile {
    std::uint64_t setup_ns = 0;
    std::uint64_t lead_ns = 0;
    std::uint64_t run_and_join_ns = 0;
    std::uint64_t collect_ns = 0;
    std::uint64_t audit_ns = 0;
    std::size_t lookup_bytes = 0;
    std::size_t sampled_index_bytes = 0;
    std::size_t worker_probe_bytes = 0;
    std::size_t output_bytes = 0;
};

struct PacedReplayResult {
    NativeTrialOptions options{};
    std::size_t expected_probes = 0;
    std::size_t attempted_jobs = 0;
    std::uint64_t elapsed_ns = 0;
    // For full probes the row index is the input index. For samples use
    // sampled_indexes to recover the input index of each retained row.
    std::vector<std::size_t> sampled_indexes;
    std::vector<NativeDispatchTiming> attempts;
    std::map<std::uint16_t, OrderBook> final_books;
    std::size_t planned_jobs = 0;
    std::size_t published_jobs = 0;
    std::size_t completed_jobs = 0;
    // Ring-full stops dispatch and drains the published prefix. A probed
    // rejected attempt has no worker timestamps.
    std::optional<std::size_t> first_full_job;
    std::optional<PacedReplayFailure> failure;

    [[nodiscard]] bool valid() const noexcept {
        return !failure && planned_jobs != 0 && published_jobs == planned_jobs &&
               completed_jobs == published_jobs && attempted_jobs == planned_jobs &&
               attempts.size() == expected_probes &&
               (options.probe_stride == 1 ? attempts.size() == planned_jobs :
                attempts.size() == sampled_indexes.size());
    }
};

inline constexpr std::size_t default_paced_timing_rows = 1'000'000;

// Pace at 1x using one steady-clock origin and one ring of ring_capacity
// waiting slots per worker. Each book has a single writer. Preallocate up to
// max_timing_rows timestamp rows. Invalid setup throws. A trial failure
// returns diagnostics and any partial books after the workers join.
[[nodiscard]] PacedReplayResult run_paced_replay(const InitializedReplayWindow& window,
                                                 std::size_t ring_capacity,
                                                 std::size_t max_timing_rows = default_paced_timing_rows,
                                                 NativeTrialOptions options = {},
                                                 ReplayProfile* profile = nullptr);

} // namespace ticktangle
