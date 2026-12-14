#include "ticktangle/busy_period.hpp"

#include <array>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {

using namespace ticktangle;

enum class Expected { on_time, intrinsic, recoverable };

struct Job {
    std::uint16_t locate;
    std::uint64_t arrival_us;
    std::uint64_t cost_us;
};

void audit(std::string_view name, std::initializer_list<Job> input, std::uint64_t barrier,
           std::uint64_t deadline_us, std::uint64_t shared_us, std::uint64_t isolated_us,
           Expected outcome) {
    constexpr std::array<std::size_t, 4> owners{};
    std::vector<ReplayJob> jobs;
    std::vector<std::uint64_t> costs;
    for (const auto& job : input) {
        jobs.push_back({jobs.size() + 1, job.arrival_us * 1000, job.locate, 'A'});
        costs.push_back(job.cost_us * 1000);
    }
    const auto shared = simulate_fifo(jobs, costs, owners, 1);
    const auto isolated = simulate_symbol_fifo(jobs, costs);
    const auto witness = BusyPeriodIndex(shared).trace(barrier);
    const auto shared_finish = witness.barrier.finish_ns;
    const auto isolated_finish = isolated[barrier - 1].finish_ns;
    const auto deadline = deadline_us * 1000;
    const bool expired = shared_finish >= deadline;
    const bool intrinsic = isolated_finish >= deadline;
    const auto observed = !expired ? Expected::on_time :
                          intrinsic ? Expected::intrinsic : Expected::recoverable;
    std::uint64_t remaining = 0;
    for (const auto& entry : witness.preceding) {
        remaining += entry.remaining_ns;
    }
    if (shared_finish != shared_us * 1000 || isolated_finish != isolated_us * 1000 ||
        observed != outcome || witness.target_only_finish_ns != isolated_finish ||
        remaining != witness.barrier.start_ns - witness.barrier.job.arrival_ns) {
        throw std::logic_error("profiler example disagrees with hand ledger: " + std::string(name));
    }
}

} // namespace

int main() {
    using enum Expected;
    try {
        audit("F1", {{1, 1, 1}}, 1, 6, 2, 2, on_time);
        audit("F2", {{2, 0, 8}, {1, 1, 1}}, 2, 6, 9, 2, recoverable);
        audit("F3", {{2, 0, 3}, {3, 0, 3}, {1, 1, 1}}, 3, 5, 7, 2, recoverable);
        audit("F4", {{1, 0, 8}, {1, 1, 1}}, 2, 6, 9, 9, intrinsic);
        audit("F5", {{2, 0, 4}, {1, 0, 1}}, 2, 5, 5, 1, recoverable);
        audit("F5 alternate input", {{1, 0, 1}, {2, 0, 4}}, 1, 5, 1, 1, on_time);
        audit("F6", {{2, 0, 3}, {1, 4, 1}}, 2, 6, 5, 5, on_time);
        audit("F7", {{2, 0, 4}, {1, 1, 2}, {1, 3, 1}}, 3, 6, 7, 4, recoverable);
        audit("F8", {{2, 0, 2}, {1, 1, 5}}, 2, 6, 7, 6, intrinsic);
        audit("F15", {{2, 0, 3}, {3, 0, 3}, {1, 1, 1}}, 3, 4, 7, 2, recoverable);
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
