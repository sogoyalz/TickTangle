#include "ticktangle/busy_period.hpp"

#include <algorithm>
#include <set>
#include <stdexcept>
#include <unordered_map>

namespace ticktangle {
namespace {

template <typename Retain>
std::uint64_t replay_prefix(const BusyPeriod& period, Retain retain) {
    auto ready = period.begin_ns;
    for (const auto& entry : period.preceding) {
        const auto& timing = entry.timing;
        if (retain(timing.job.stock_locate)) {
            ready = std::max(ready, timing.job.arrival_ns) + (timing.finish_ns - timing.start_ns);
        }
    }
    const auto& barrier = period.barrier;
    return std::max(ready, barrier.job.arrival_ns) + (barrier.finish_ns - barrier.start_ns);
}

} // namespace

std::vector<RivalRemoval> BusyPeriod::remove_each_rival(std::uint64_t deadline_ns) const {
    if (deadline_ns <= barrier.job.arrival_ns) {
        throw std::invalid_argument("rival removal requires a positive quote lifetime");
    }
    std::set<std::uint16_t> rivals;
    for (const auto& entry : preceding) {
        const auto locate = entry.timing.job.stock_locate;
        if (locate != barrier.job.stock_locate) {
            rivals.insert(locate);
        }
    }
    std::vector<RivalRemoval> removals;
    removals.reserve(rivals.size());
    for (const auto rival : rivals) {
        const auto finish = replay_prefix(*this, [rival](auto locate) { return locate != rival; });
        removals.push_back({rival, finish, barrier.finish_ns - finish,
                            barrier.finish_ns >= deadline_ns && finish < deadline_ns});
    }
    return removals;
}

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
    result.target_only_finish_ns = replay_prefix(result, [&](auto locate) {
        return locate == target->job.stock_locate;
    });
    return result;
}

} // namespace ticktangle
