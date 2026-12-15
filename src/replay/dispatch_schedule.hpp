#pragma once

#include "ticktangle/paced_replay.hpp"

namespace ticktangle::detail {

// The waits are absolute offsets from the trial origin. Neither a late
// attempt nor time spent publishing can change any following offset.
template <typename Wait, typename ReadClock, typename RingFor>
std::optional<std::size_t> dispatch_schedule(std::span<const NativeReplayJob> jobs,
                                            std::span<NativeDispatchTiming> timings,
                                            Wait wait_until, ReadClock read_clock, RingFor ring_for) {
    for (std::size_t index = 0; index < jobs.size(); ++index) {
        const auto& job = jobs[index];
        if (!wait_until(job.due_offset_ns)) {
            break; // A worker failed. The caller joins and propagates its error.
        }
        auto& timing = timings[index];
        timing.attempt_ns = read_clock();
        timing.due_ns = job.due_offset_ns;
        auto& ring = ring_for(job.worker);
        timing.before_publish_ns = read_clock();
        if (!ring.try_push(index)) {
            return index;
        }
    }
    return std::nullopt;
}

} // namespace ticktangle::detail
