#include "ticktangle/fifo_replay.hpp"

#include <algorithm>
#include <limits>
#include <stdexcept>

namespace ticktangle {

std::vector<JobTiming> simulate_fifo(
    std::span<const ReplayJob> jobs, std::span<const std::uint64_t> costs_ns,
    std::span<const std::size_t> owners, std::size_t worker_count) {
    if (worker_count == 0 || jobs.size() != costs_ns.size()) {
        throw std::invalid_argument("invalid worker or service-cost inventory");
    }

    std::vector<std::uint64_t> available(worker_count, 0);
    std::vector<JobTiming> timings;
    timings.reserve(jobs.size());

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
        timings.push_back({job, worker, start, finish});
        available[worker] = finish;
    }
    return timings;
}

} // namespace ticktangle
