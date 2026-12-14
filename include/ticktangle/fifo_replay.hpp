#pragma once

#include "ticktangle/replay_job.hpp"

#include <cstddef>
#include <span>
#include <vector>

namespace ticktangle {

struct JobTiming {
    ReplayJob job;
    std::size_t worker;
    std::uint64_t start_ns;
    std::uint64_t finish_ns;
};

// Owners are indexed by stock locate. Each job has one positive cost in input
// order. Initial worker availability is zero. Ties preserve source order.
[[nodiscard]] std::vector<JobTiming> simulate_fifo(
    std::span<const ReplayJob> jobs, std::span<const std::uint64_t> costs_ns,
    std::span<const std::size_t> owners, std::size_t worker_count);

// Give each stock its own FIFO clock with the same arrivals and costs.
// The returned worker field is the stock locate.
[[nodiscard]] std::vector<JobTiming> simulate_symbol_fifo(
    std::span<const ReplayJob> jobs, std::span<const std::uint64_t> costs_ns);

struct ReplayWindow {
    std::uint64_t begin_ns;
    std::uint64_t end_ns;
};

// Advance the complete session using the same owners and costs as full replay.
// Emit only jobs arriving in [begin_ns, end_ns), with their original start and
// finish times. Earlier jobs warm up the queues, including masked book work.
[[nodiscard]] std::vector<JobTiming> simulate_fifo_window(
    std::span<const ReplayJob> jobs, std::span<const std::uint64_t> costs_ns,
    std::span<const std::size_t> owners, std::size_t worker_count, ReplayWindow window);

} // namespace ticktangle
