#pragma once

#include <cstddef>
#include <cstdint>

namespace ticktangle {

struct ClockProbe {
    std::size_t samples;
    std::uint64_t min_positive_step_ns;
    std::uint64_t median_read_pair_ns;
    std::uint64_t p99_read_pair_ns;
    std::size_t backward_reads;
    std::size_t cross_thread_violations;
    std::uint64_t max_cross_thread_bracket_ns;
};

[[nodiscard]] ClockProbe probe_steady_clock(std::size_t samples);

} // namespace ticktangle
