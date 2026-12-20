#pragma once

#include <chrono>
#if defined(__APPLE__) && defined(__GLIBCXX__)
#include <time.h>
#endif

namespace ticktangle {
#if defined(__APPLE__) && defined(__GLIBCXX__)
// Some macOS libstdc++ builds return wall-clock readings for steady_clock.
// Use the same monotonic domain for the probe, dispatch and benchmark deltas.
struct MeasurementClock {
    using duration = std::chrono::nanoseconds;
    using rep = duration::rep;
    using period = duration::period;
    using time_point = std::chrono::time_point<MeasurementClock>;
    static constexpr bool is_steady = true;

    static time_point now() noexcept {
        return time_point(duration(clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW)));
    }
};
#else
using MeasurementClock = std::chrono::steady_clock;
#endif
} // namespace ticktangle
