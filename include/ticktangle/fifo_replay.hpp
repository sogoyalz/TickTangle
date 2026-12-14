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

} // namespace ticktangle
