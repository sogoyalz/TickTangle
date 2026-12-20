#include "ticktangle/measurement_clock.hpp"
#include "ticktangle/clock_probe.hpp"

#include <algorithm>
#include <barrier>
#include <chrono>
#include <stdexcept>
#include <thread>
#include <vector>

namespace ticktangle {
namespace {

using Clock = ticktangle::MeasurementClock;

std::uint64_t elapsed_ns(Clock::time_point first, Clock::time_point last) {
    return static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(last - first).count());
}

} // namespace

ClockProbe probe_steady_clock(std::size_t samples) {
    static_assert(Clock::is_steady);
    if (samples == 0 || samples > 1'000'000) {
        throw std::invalid_argument("clock probe sample count must be between 1 and 1000000");
    }

    ClockProbe result{samples, 0, 0, 0, 0, 0, 0};
    std::vector<std::uint64_t> pairs;
    pairs.reserve(samples);
    for (std::size_t index = 0; index < samples; ++index) {
        const auto first = Clock::now();
        const auto last = Clock::now();
        if (last < first) {
            ++result.backward_reads;
            continue;
        }
        const auto elapsed = elapsed_ns(first, last);
        if (elapsed != 0 && (result.min_positive_step_ns == 0 || elapsed < result.min_positive_step_ns)) {
            result.min_positive_step_ns = elapsed;
        }
        pairs.push_back(elapsed);
    }
    if (!pairs.empty()) {
        std::ranges::sort(pairs);
        result.median_read_pair_ns = pairs[(pairs.size() - 1) / 2];
        result.p99_read_pair_ns = pairs[(99 * pairs.size() + 99) / 100 - 1];
    }

    std::barrier handoff(2);
    Clock::time_point remote;
    const std::jthread observer([&] {
        for (std::size_t index = 0; index < samples; ++index) {
            handoff.arrive_and_wait();
            remote = Clock::now();
            handoff.arrive_and_wait();
        }
    });
    for (std::size_t index = 0; index < samples; ++index) {
        const auto first = Clock::now();
        handoff.arrive_and_wait();
        handoff.arrive_and_wait();
        const auto last = Clock::now();
        if (remote < first || remote > last) {
            ++result.cross_thread_violations;
        }
        if (last >= first) {
            result.max_cross_thread_bracket_ns =
                std::max(result.max_cross_thread_bracket_ns, elapsed_ns(first, last));
        }
    }
    return result;
}

} // namespace ticktangle
