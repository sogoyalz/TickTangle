#pragma once

#include "ticktangle/native_replay_window.hpp"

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

struct PacedReplayResult {
    // Rows use the input window's job indexes, including warm-up jobs.
    std::vector<NativeDispatchTiming> attempts;
    std::map<std::uint16_t, OrderBook> final_books;
    std::size_t completed_jobs = 0;
    // When full, the final attempt was rejected and the books reflect the
    // drained prefix. That final row has no worker timestamps.
    std::optional<std::size_t> first_full_job;
};

// Pace at 1x using one steady-clock origin and one ring of ring_capacity
// waiting slots per worker. Each book has a single writer. Invalid input or
// a worker exception throws. A full ring returns an incomplete trial.
[[nodiscard]] PacedReplayResult run_paced_replay(const InitializedReplayWindow& window,
                                                 std::size_t ring_capacity);

} // namespace ticktangle
