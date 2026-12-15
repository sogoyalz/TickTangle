#pragma once

#include "ticktangle/fifo_replay.hpp"
#include "ticktangle/order_book.hpp"

#include <iosfwd>
#include <map>
#include <vector>

namespace ticktangle {

struct NativeReplayJob {
    std::uint64_t ordinal;
    std::uint64_t due_offset_ns;
    std::size_t worker;
    OrderDelta delta;
};

struct WorkerBacklog {
    std::uint64_t full_prefix_ns;
    std::uint64_t warmup_only_ns;
};

struct InitializedReplayWindow {
    // Clone the books for each trial. All order mutations before warmup_begin
    // are in this snapshot; later listings start with empty books.
    std::map<std::uint16_t, OrderBook> initial_books;
    std::vector<NativeReplayJob> jobs;
    std::size_t first_measured_job = 0;
    std::vector<WorkerBacklog> backlog_at_measurement;

    [[nodiscard]] bool modeled_prefix_converged() const noexcept;
};

// Prepare [warmup_begin_ns, measurement.end_ns) from a complete archive
// containing Start and End of Market Hours events.
// Due offsets use the first retained job as zero. The window must include a
// measured job and fit within max_jobs. The backlog check uses an explicit
// constant service cost and compares session-start and warm-up-only queues.
[[nodiscard]] InitializedReplayWindow prepare_native_replay_window(
    std::istream& archive, std::uint64_t warmup_begin_ns, ReplayWindow measurement,
    std::span<const std::size_t> owners, std::size_t worker_count,
    std::uint64_t modeled_cost_ns, std::size_t max_jobs);

} // namespace ticktangle
