#include "ticktangle/fifo_replay.hpp"

#include <array>
#include <deque>
#include <iostream>
#include <limits>
#include <random>
#include <stdexcept>

namespace {

using namespace ticktangle;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::logic_error(message);
    }
}

template <typename Exception, typename Action>
void require_rejected(Action action) {
    try {
        action();
    } catch (const Exception&) {
        return;
    }
    throw std::logic_error("invalid replay accepted");
}

void check_window_against_full(std::span<const JobTiming> full,
                               std::span<const JobTiming> window_timings, ReplayWindow window) {
    std::size_t index = 0;
    for (const auto& expected : full) {
        if (expected.job.arrival_ns < window.begin_ns || expected.job.arrival_ns >= window.end_ns) {
            continue;
        }
        require(index < window_timings.size(), "window lost a full-session timing");
        const auto& actual = window_timings[index++];
        require(actual.job.ordinal == expected.job.ordinal &&
                    actual.job.arrival_ns == expected.job.arrival_ns &&
                    actual.job.stock_locate == expected.job.stock_locate &&
                    actual.job.message_type == expected.job.message_type &&
                    actual.worker == expected.worker && actual.start_ns == expected.start_ns &&
                    actual.finish_ns == expected.finish_ns,
                "window timing differs from uninterrupted replay");
    }
    require(index == window_timings.size(), "window emitted out-of-range jobs");
}

void check_backlog_carry() {
    constexpr std::array jobs{
        ReplayJob{1, 0, 1, 'A'}, ReplayJob{3, 1, 2, 'A'}, ReplayJob{4, 2, 1, 'X'},
        ReplayJob{7, 5, 2, 'E'}, ReplayJob{8, 5, 1, 'D'}, ReplayJob{9, 6, 3, 'A'},
        ReplayJob{10, 8, 3, 'D'},
    };
    constexpr std::array<std::uint64_t, 7> costs{10, 2, 3, 2, 1, 4, 1};
    constexpr std::array<std::size_t, 4> owners{0, 0, 1, 0};
    constexpr ReplayWindow window{5, 8};

    const auto full = simulate_fifo(jobs, costs, owners, 2);
    const auto carried = simulate_fifo_window(jobs, costs, owners, 2, window);
    check_window_against_full(full, carried, window);
    require(carried.size() == 3 && carried[0].start_ns == 5 && carried[0].finish_ns == 7 &&
                carried[1].start_ns == 13 && carried[1].finish_ns == 14 &&
                carried[2].start_ns == 14 && carried[2].finish_ns == 18,
            "window did not preserve busy and idle worker clocks independently");
    const auto cold = simulate_fifo(std::span{jobs}.subspan(3), std::span{costs}.subspan(3), owners, 2);
    require(cold[1].start_ns == 5 && carried[1].start_ns - cold[1].start_ns == 8,
            "fixture did not expose the delay lost by a cold start");
    require(simulate_fifo_window(jobs, costs, owners, 2, {20, 25}).empty(),
            "empty window emitted a timing");
    require_rejected<std::invalid_argument>([&] {
        (void)simulate_fifo_window(jobs, costs, owners, 2, {8, 8});
    });
    require_rejected<std::invalid_argument>([&] {
        (void)simulate_fifo_window(jobs, costs, owners, 2, {8, 5});
    });
}

void check_waiting_list() {
    constexpr std::size_t worker_count = 3;
    constexpr std::array<std::size_t, 6> owners{0, 0, 1, 2, 0, 1};
    std::mt19937 random(73);
    for (int history = 0; history < 100; ++history) {
        std::vector<ReplayJob> jobs;
        std::vector<std::uint64_t> costs;
        std::uint64_t arrival = 0;
        for (std::uint64_t index = 0; index < 200; ++index) {
            arrival += random() % 4;
            jobs.push_back({(index + 1) * 2, arrival,
                            static_cast<std::uint16_t>(1 + random() % 5), 'A'});
            costs.push_back(1 + random() % 12);
        }

        const auto actual = simulate_fifo(jobs, costs, owners, worker_count);
        constexpr std::array<std::size_t, 6> dedicated_owners{0, 4, 1, 3, 0, 2};
        const auto dedicated = simulate_fifo(jobs, costs, dedicated_owners, 5);
        const auto isolated = simulate_symbol_fifo(jobs, costs);
        require(isolated.size() == jobs.size(), "isolated replay changed the job count");
        for (std::size_t index = 0; index < jobs.size(); ++index) {
            require(isolated[index].job.ordinal == jobs[index].ordinal &&
                        isolated[index].worker == jobs[index].stock_locate &&
                        isolated[index].start_ns == dedicated[index].start_ns &&
                        isolated[index].finish_ns == dedicated[index].finish_ns &&
                        isolated[index].finish_ns <= actual[index].finish_ns,
                    "isolated timing disagrees with the dedicated-worker replay");
        }
        const std::uint64_t cut = random() % (arrival + 1);
        const ReplayWindow window{cut, cut + 1 + random() % 75};
        const auto selected = simulate_fifo_window(jobs, costs, owners, worker_count, window);
        check_window_against_full(actual, selected, window);
        std::array<std::deque<std::size_t>, worker_count> waiting;
        std::array<std::uint64_t, worker_count> finish{};
        for (std::uint64_t now = 0, next = 0; ; ++now) {
            while (next < jobs.size() && jobs[next].arrival_ns == now) {
                waiting[owners[jobs[next].stock_locate]].push_back(next);
                ++next;
            }
            bool busy = false;
            for (std::size_t worker = 0; worker < worker_count; ++worker) {
                if (finish[worker] <= now && !waiting[worker].empty()) {
                    const auto index = waiting[worker].front();
                    waiting[worker].pop_front();
                    finish[worker] = now + costs[index];
                    require(actual[index].worker == worker && actual[index].start_ns == now &&
                                actual[index].finish_ns == finish[worker],
                            "FIFO disagrees with explicit tick-by-tick waiting list");
                }
                busy |= finish[worker] > now;
            }
            if (!busy && next == jobs.size()) {
                break;
            }
        }
    }
}

void check_invalid_inputs() {
    std::array jobs{ReplayJob{1, 7, 1, 'A'}, ReplayJob{3, 7, 1, 'D'}};
    std::array<std::uint64_t, 2> costs{2, 5};
    constexpr std::array<std::size_t, 2> owners{0, 0};
    const auto run = [&] { (void)simulate_fifo(jobs, costs, owners, 1); };
    const auto tied = simulate_fifo(jobs, costs, owners, 1);
    require(tied[0].start_ns == 7 && tied[0].finish_ns == 9 &&
                tied[1].start_ns == 9 && tied[1].finish_ns == 14,
            "tied arrivals did not preserve source order");

    require_rejected<std::invalid_argument>([&] { (void)simulate_fifo(jobs, {}, owners, 1); });
    require_rejected<std::invalid_argument>([&] { (void)simulate_fifo(jobs, costs, owners, 0); });
    jobs[1].arrival_ns = 6;
    require_rejected<std::invalid_argument>(run);
    jobs[1].arrival_ns = 7;
    jobs[1].ordinal = 1;
    require_rejected<std::invalid_argument>(run);
    jobs[1].ordinal = 3;
    jobs[1].stock_locate = 2;
    require_rejected<std::invalid_argument>(run);
    jobs[1].stock_locate = 1;
    costs[1] = 0;
    require_rejected<std::invalid_argument>(run);
    costs[1] = std::numeric_limits<std::uint64_t>::max();
    require_rejected<std::overflow_error>(run);
    require_rejected<std::overflow_error>([&] { (void)simulate_symbol_fifo(jobs, costs); });
    require(simulate_symbol_fifo({}, {}).empty(), "empty isolation run emitted timings");
    constexpr std::array sparse{
        ReplayJob{1, 3, 65'535, 'A'}, ReplayJob{2, 3, 1, 'A'},
        ReplayJob{9, 3, 65'535, 'D'},
    };
    constexpr std::array<std::uint64_t, 3> sparse_costs{4, 1, 2};
    const auto isolated = simulate_symbol_fifo(sparse, sparse_costs);
    require(isolated[0].finish_ns == 7 && isolated[1].finish_ns == 4 &&
                isolated[2].start_ns == 7 && isolated[2].finish_ns == 9,
            "sparse locates aliased clocks or lost same-symbol backlog");
}

} // namespace

int main() {
    try {
        check_backlog_carry();
        check_waiting_list();
        check_invalid_inputs();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
