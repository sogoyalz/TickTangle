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
}

} // namespace

int main() {
    try {
        check_waiting_list();
        check_invalid_inputs();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
