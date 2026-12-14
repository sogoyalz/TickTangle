#include "ticktangle/busy_period.hpp"

#include <algorithm>
#include <stdexcept>
#include <unordered_map>

namespace ticktangle {

BusyPeriodIndex::BusyPeriodIndex(std::span<const JobTiming> timings)
    : timings_(timings), previous_busy_(timings.size(), timings.size()) {
    std::unordered_map<std::size_t, std::size_t> last_by_worker;
    for (std::size_t index = 0; index < timings.size(); ++index) {
        const auto& timing = timings[index];
        if (timing.job.ordinal == 0 || timing.finish_ns <= timing.start_ns ||
            (index != 0 && (timings[index - 1].job.ordinal >= timing.job.ordinal ||
                           timings[index - 1].job.arrival_ns > timing.job.arrival_ns))) {
            throw std::invalid_argument("invalid timing order for busy-period trace");
        }
        const auto [last, first] = last_by_worker.try_emplace(timing.worker, index);
        const auto worker_ready = first ? 0 : timings[last->second].finish_ns;
        if (timing.start_ns != std::max(worker_ready, timing.job.arrival_ns)) {
            throw std::invalid_argument("timing does not describe a complete FIFO replay");
        }
        if (!first && worker_ready > timing.job.arrival_ns) {
            previous_busy_[index] = last->second;
        }
        last->second = index;
    }
}

BusyPeriod BusyPeriodIndex::trace(std::uint64_t barrier_ordinal) const {
    const auto target = std::ranges::lower_bound(
        timings_, barrier_ordinal, {}, [](const JobTiming& timing) { return timing.job.ordinal; });
    if (target == timings_.end() || target->job.ordinal != barrier_ordinal) {
        throw std::invalid_argument("unknown busy-period barrier");
    }

    const auto arrival = target->job.arrival_ns;
    BusyPeriod result{*target, target->start_ns, 0, {}};
    const auto target_index = static_cast<std::size_t>(target - timings_.begin());
    for (auto index = previous_busy_[target_index]; index != timings_.size();
         index = previous_busy_[index]) {
        const auto& job = timings_[index];
        result.begin_ns = job.start_ns;
        const auto role = job.finish_ns <= arrival ? QueueRole::completed_before_arrival :
                          job.start_ns < arrival ? QueueRole::in_service : QueueRole::queued_ahead;
        const auto remaining = job.finish_ns > arrival ? job.finish_ns - std::max(job.start_ns, arrival) : 0;
        result.preceding.push_back({job, role, remaining});
    }
    std::ranges::reverse(result.preceding);

    // With the same arrivals, deleting jobs from this FIFO prefix cannot
    // increase any retained finish, so the replay remains within the clock range.
    std::uint64_t own_ready = result.begin_ns;
    for (const auto& entry : result.preceding) {
        const auto& job = entry.timing;
        if (job.job.stock_locate == target->job.stock_locate) {
            own_ready = std::max(own_ready, job.job.arrival_ns) + (job.finish_ns - job.start_ns);
        }
    }
    result.target_only_finish_ns = std::max(own_ready, arrival) + (target->finish_ns - target->start_ns);
    return result;
}

} // namespace ticktangle
