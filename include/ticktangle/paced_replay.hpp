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

struct PacedReplayResult {
    // Rows use the input window's job indexes, including warm-up jobs.
    std::vector<NativeDispatchTiming> attempts;
    std::map<std::uint16_t, OrderBook> final_books;
    std::size_t planned_jobs = 0;
    std::size_t published_jobs = 0;
    std::size_t completed_jobs = 0;
    // When full, the final attempt was rejected and the books reflect the
    // drained prefix. That final row has no worker timestamps.
    std::optional<std::size_t> first_full_job;
    std::optional<PacedReplayFailure> failure;

    [[nodiscard]] bool valid() const noexcept {
        return !failure && planned_jobs != 0 && published_jobs == planned_jobs &&
               completed_jobs == published_jobs && attempts.size() == published_jobs;
    }
};

inline constexpr std::size_t default_paced_timing_rows = 1'000'000;

// Pace at 1x using one steady-clock origin and one ring of ring_capacity
// waiting slots per worker. Each book has a single writer. Preallocate up to
// max_timing_rows timestamp rows. Invalid setup throws. A trial failure
// returns diagnostics and any partial books after the workers join.
[[nodiscard]] PacedReplayResult run_paced_replay(const InitializedReplayWindow& window,
                                                 std::size_t ring_capacity,
                                                 std::size_t max_timing_rows = default_paced_timing_rows);

} // namespace ticktangle
