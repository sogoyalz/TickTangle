#include "ticktangle/clock_probe.hpp"

#include <exception>
#include <iostream>

int main() {
    try {
        const auto result = ticktangle::probe_steady_clock(4096);
        std::cout << "samples\t" << result.samples << '\n'
                  << "min_positive_step_ns\t" << result.min_positive_step_ns << '\n'
                  << "median_read_pair_ns\t" << result.median_read_pair_ns << '\n'
                  << "p99_read_pair_ns\t" << result.p99_read_pair_ns << '\n'
                  << "backward_reads\t" << result.backward_reads << '\n'
                  << "cross_thread_violations\t" << result.cross_thread_violations << '\n'
                  << "max_cross_thread_bracket_ns\t" << result.max_cross_thread_bracket_ns << '\n';
        return (result.backward_reads == 0 && result.cross_thread_violations == 0 &&
                result.min_positive_step_ns != 0) ? 0 : 1;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
