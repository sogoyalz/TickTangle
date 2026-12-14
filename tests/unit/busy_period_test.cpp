#include "ticktangle/busy_period.hpp"

#include <array>
#include <iostream>
#include <random>
#include <stdexcept>

namespace {

using namespace ticktangle;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::logic_error(message);
    }
}

void check_direct_and_inherited() {
    constexpr std::array jobs{
        ReplayJob{1, 0, 2, 'A'}, ReplayJob{2, 1, 1, 'A'}, ReplayJob{4, 1, 3, 'A'},
        ReplayJob{5, 3, 1, 'E'}, ReplayJob{6, 6, 1, 'X'}, ReplayJob{9, 8, 1, 'D'},
    };
    constexpr std::array<std::uint64_t, 6> costs{4, 2, 20, 1, 1, 1};
    constexpr std::array<std::size_t, 4> owners{0, 0, 0, 1};
    const auto timings = simulate_fifo(jobs, costs, owners, 2);
    const BusyPeriodIndex index(timings);

    const auto direct = index.trace(5);
    require(direct.begin_ns == 0 && direct.barrier.start_ns == 6 &&
                direct.barrier.finish_ns == 7 && direct.target_only_finish_ns == 4 &&
                direct.preceding.size() == 2,
            "wrong direct busy period or target-only finish");
    const auto& rival = direct.preceding[0];
    const auto& own = direct.preceding[1];
    require(rival.timing.job.ordinal == 1 && rival.role == QueueRole::in_service &&
                rival.remaining_ns == 1 && own.timing.job.ordinal == 2 &&
                own.role == QueueRole::queued_ahead && own.remaining_ns == 2,
            "wrong in-service or queued residual");

    const auto inherited = index.trace(6);
    require(inherited.preceding.size() == 3 && inherited.barrier.start_ns == 7 &&
                inherited.target_only_finish_ns == 7 &&
                inherited.preceding[0].role == QueueRole::completed_before_arrival &&
                inherited.preceding[0].remaining_ns == 0,
            "wrong history for the later barrier");

    const auto idle = index.trace(9);
    require(idle.preceding.empty() && idle.begin_ns == 8 && idle.target_only_finish_ns == 9,
            "trace crossed an idle boundary");
}

void check_rival_already_finished() {
    constexpr std::array jobs{
        ReplayJob{1, 0, 2, 'A'}, ReplayJob{2, 1, 1, 'A'}, ReplayJob{3, 5, 1, 'D'},
    };
    constexpr std::array<std::uint64_t, 3> costs{4, 2, 1};
    constexpr std::array<std::size_t, 3> owners{0, 0, 0};
    const auto timings = simulate_fifo(jobs, costs, owners, 1);
    const auto trace = BusyPeriodIndex(timings).trace(3);
    require(trace.preceding.size() == 2 && trace.barrier.finish_ns == 7 &&
                trace.target_only_finish_ns == 6,
            "earlier rival did not carry delay into the target");
    require(trace.preceding[0].role == QueueRole::completed_before_arrival &&
                trace.preceding[0].remaining_ns == 0 &&
                trace.preceding[1].role == QueueRole::in_service &&
                trace.preceding[1].remaining_ns == 1,
            "historical rival incorrectly counted as residual work");
}

void check_generated() {
    constexpr std::array<std::size_t, 5> owners{0, 1, 0, 1, 0};
    std::mt19937 random(17);
    std::vector<ReplayJob> jobs;
    std::vector<std::uint64_t> costs;
    std::uint64_t arrival = 0;
    for (std::uint64_t ordinal = 1; ordinal <= 400; ++ordinal) {
        arrival += random() % 10;
        jobs.push_back({ordinal, arrival, static_cast<std::uint16_t>(1 + random() % 4), 'A'});
        costs.push_back(1 + random() % 12);
    }
    const auto shared = simulate_fifo(jobs, costs, owners, 2);
    const auto isolated = simulate_symbol_fifo(jobs, costs);
    const BusyPeriodIndex index(shared);
    for (std::size_t row = 0; row < jobs.size(); ++row) {
        const auto trace = index.trace(jobs[row].ordinal);
        std::uint64_t remaining = 0;
        for (const auto& job : trace.preceding) {
            require(job.timing.worker == trace.barrier.worker &&
                        job.timing.job.ordinal < trace.barrier.job.ordinal,
                    "busy-period trace included another worker or a later job");
            remaining += job.remaining_ns;
        }
        require(trace.target_only_finish_ns == isolated[row].finish_ns &&
                    remaining == shared[row].start_ns - jobs[row].arrival_ns,
                "busy-period replay or residual sum disagreed with the full-session clocks");
    }
}

} // namespace

int main() {
    try {
        check_direct_and_inherited();
        check_rival_already_finished();
        check_generated();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
