#include "ticktangle/fifo_replay.hpp"

#include <algorithm>
#include <limits>
#include <numeric>
#include <optional>
#include <stdexcept>

namespace ticktangle {
namespace {

std::vector<JobTiming> simulate(
    std::span<const ReplayJob> jobs, std::span<const std::uint64_t> costs_ns,
    std::span<const std::size_t> owners, std::size_t worker_count,
    std::optional<ReplayWindow> window) {
    if (worker_count == 0 || jobs.size() != costs_ns.size()) {
        throw std::invalid_argument("invalid worker or service-cost inventory");
    }

    std::vector<std::uint64_t> available(worker_count, 0);
    std::vector<JobTiming> timings;
    if (!window) {
        timings.reserve(jobs.size());
    }

    for (std::size_t index = 0; index < jobs.size(); ++index) {
        const auto& job = jobs[index];
        const auto cost = costs_ns[index];
        if (job.ordinal == 0 || job.stock_locate == 0 || job.stock_locate >= owners.size() ||
            owners[job.stock_locate] >= worker_count || cost == 0) {
            throw std::invalid_argument("invalid replay job, owner, or service cost");
        }
        if (index > 0 && (job.ordinal <= jobs[index - 1].ordinal ||
                          job.arrival_ns < jobs[index - 1].arrival_ns)) {
            throw std::invalid_argument("replay jobs are out of source order");
        }
        const auto worker = owners[job.stock_locate];
        const auto start = std::max(job.arrival_ns, available[worker]);
        if (cost > std::numeric_limits<std::uint64_t>::max() - start) {
            throw std::overflow_error("FIFO completion exceeds the replay clock");
        }
        const auto finish = start + cost;
        if (!window || (job.arrival_ns >= window->begin_ns && job.arrival_ns < window->end_ns)) {
            timings.push_back({job, worker, start, finish});
        }
        available[worker] = finish;
    }
    return timings;
}

} // namespace

std::vector<JobTiming> simulate_fifo(
    std::span<const ReplayJob> jobs, std::span<const std::uint64_t> costs_ns,
    std::span<const std::size_t> owners, std::size_t worker_count) {
    return simulate(jobs, costs_ns, owners, worker_count, std::nullopt);
}

std::vector<JobTiming> simulate_symbol_fifo(
    std::span<const ReplayJob> jobs, std::span<const std::uint64_t> costs_ns) {
    std::size_t clock_count = 1;
    for (const auto& job : jobs) {
        clock_count = std::max(clock_count, static_cast<std::size_t>(job.stock_locate) + 1);
    }
    std::vector<std::size_t> owners(clock_count);
    std::iota(owners.begin(), owners.end(), std::size_t{0});
    return simulate(jobs, costs_ns, owners, clock_count, std::nullopt);
}

std::vector<JobTiming> simulate_fifo_window(
    std::span<const ReplayJob> jobs, std::span<const std::uint64_t> costs_ns,
    std::span<const std::size_t> owners, std::size_t worker_count, ReplayWindow window) {
    if (window.begin_ns >= window.end_ns) {
        throw std::invalid_argument("replay window must have positive duration");
    }
    return simulate(jobs, costs_ns, owners, worker_count, window);
}

} // namespace ticktangle
