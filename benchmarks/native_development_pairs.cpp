#include "ticktangle/paced_replay.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string_view>

namespace {

using namespace ticktangle;

constexpr std::size_t ring_capacity = 1'024;
constexpr std::size_t warmup_bursts = 8;
constexpr std::size_t measured_bursts = 64;
constexpr std::uint64_t burst_spacing_ns = 250'000;
constexpr std::array<std::size_t, 4> orders_per_burst{8, 8, 2, 2};
constexpr std::array<std::array<std::size_t, 4>, 2> placements{{{0, 0, 1, 1}, {0, 1, 0, 1}}};

InitializedReplayWindow make_window(bool staggered) {
    InitializedReplayWindow result;
    result.backlog_at_measurement.resize(2);
    for (std::uint16_t locate = 1; locate <= orders_per_burst.size(); ++locate) {
        auto& book = result.initial_books.try_emplace(locate, locate).first->second;
        book.apply({{'A', locate, 0, 0}, AddOrder{1, OrderSide::buy, 10, {}, 100, {}}});
        book.apply({{'A', locate, 0, 0}, AddOrder{2, OrderSide::sell, 10, {}, 120, {}}});
    }
    for (std::size_t burst = 0; burst < warmup_bursts + measured_bursts; ++burst) {
        const auto base_due = burst * burst_spacing_ns;
        for (std::size_t stock = 0; stock < orders_per_burst.size(); ++stock) {
            const auto locate = static_cast<std::uint16_t>(stock + 1);
            const auto due = base_due + (staggered ? stock * 50'000 : 0);
            for (std::size_t order = 0; order < orders_per_burst[stock]; ++order) {
                const auto id = 3 + burst * orders_per_burst[stock] + order;
                result.jobs.push_back({result.jobs.size() + 1, due, 0,
                                       {{'A', locate, 0, due}, AddOrder{id, OrderSide::buy, 10, {}, 110, {}}}});
                // Leave one order per symbol per burst to exercise final-state checks.
                if (order != 0) {
                    result.jobs.push_back({result.jobs.size() + 1, due, 0,
                                           {{'D', locate, 0, due}, DeleteOrder{id}}});
                }
            }
        }
        if (burst + 1 == warmup_bursts) {
            result.first_measured_job = result.jobs.size();
        }
    }
    return result;
}

bool same_books(const std::map<std::uint16_t, OrderBook>& left, const std::map<std::uint16_t, OrderBook>& right) {
    if (left.size() != right.size()) {
        return false;
    }
    return std::ranges::all_of(left, [&](const auto& entry) {
        const auto match = right.find(entry.first);
        return match != right.end() && entry.second.orders() == match->second.orders() &&
               entry.second.bids() == match->second.bids() && entry.second.asks() == match->second.asks();
    });
}

std::string_view failure_name(const PacedReplayResult& result) {
    if (!result.failure) {
        return result.valid() ? "ok" : "incomplete";
    }
    switch (result.failure->reason) {
    case PacedReplayFailureReason::ring_full: return "ring_full";
    case PacedReplayFailureReason::timestamp_capacity: return "timestamp_capacity";
    case PacedReplayFailureReason::worker_error: return "worker_error";
    case PacedReplayFailureReason::missing_completion: return "missing_completion";
    case PacedReplayFailureReason::invalid_timestamp: return "invalid_timestamp";
    }
    throw std::logic_error("unknown paced replay failure reason");
}

void write_percentile(std::vector<std::uint64_t>& values, std::size_t percentile) {
    std::cout << ',';
    if (!values.empty()) {
        std::ranges::sort(values);
        const auto rank = (percentile * values.size() + 99) / 100;
        std::cout << values[rank - 1];
    }
}

void write_trial(std::string_view window_name, std::size_t pair, std::size_t position, std::size_t placement,
                 const InitializedReplayWindow& window, const std::map<std::uint16_t, OrderBook>& serial) {
    const auto result = run_paced_replay(window, ring_capacity, window.jobs.size());
    const bool state_matches = same_books(result.final_books, serial);
    const auto status = result.valid() && !state_matches ? "state_mismatch" : failure_name(result);

    std::vector<std::uint64_t> lag, routing, service, total;
    for (std::size_t index = window.first_measured_job; index < result.attempts.size(); ++index) {
        const auto& row = result.attempts[index];
        if (row.attempt_ns >= row.due_ns) {
            lag.push_back(row.attempt_ns - row.due_ns);
        }
        if (result.valid() && state_matches) {
            routing.push_back(row.before_publish_ns - row.attempt_ns);
            service.push_back(*row.worker_finish_ns - *row.worker_start_ns);
            total.push_back(*row.worker_finish_ns - row.due_ns);
        }
    }
    std::cout << window_name << ',' << pair << ',' << position << ',' << (placement == 0 ? 'A' : 'B')
              << ',' << status << ',' << result.planned_jobs << ',' << result.published_jobs << ','
              << result.completed_jobs << ',' << state_matches << ',' << lag.size() << ',';
    if (result.failure && result.failure->job_index) {
        std::cout << *result.failure->job_index;
    }
    write_percentile(lag, 99);
    write_percentile(routing, 50);
    write_percentile(service, 50);
    write_percentile(total, 99);
    std::cout << '\n';
}

void run_pairs(bool staggered, std::mt19937& rng) {
    const auto source = make_window(staggered);
    auto serial = source.initial_books;
    for (const auto& job : source.jobs) {
        serial.at(job.delta.header.stock_locate).apply(job.delta);
    }
    auto windows = std::array{source, source};
    for (std::size_t placement = 0; placement < placements.size(); ++placement) {
        auto& window = windows[placement];
        for (auto& job : window.jobs) {
            job.worker = placements[placement][job.delta.header.stock_locate - 1];
        }
        // Pair zero is the two unscored warm-up trials and retains failure diagnostics.
        write_trial(staggered ? "staggered" : "aligned", 0, placement + 1, placement, window, serial);
    }
    std::array<std::size_t, 10> order{0, 0, 0, 0, 0, 1, 1, 1, 1, 1};
    std::ranges::shuffle(order, rng);
    for (std::size_t pair = 0; pair < order.size(); ++pair) {
        const auto first = order[pair];
        for (const auto placement : {first, 1 - first}) {
            write_trial(staggered ? "staggered" : "aligned", pair + 1, placement == first ? 1 : 2,
                        placement, windows[placement], serial);
        }
    }
}

} // namespace

int main() {
    try {
        std::mt19937 rng(1729);
        std::cout << "window,pair,position,placement,status,planned,published,completed,state_matches,lag_rows,"
                     "failed_job_index,p99_lag_ns,p50_routing_ns,p50_service_ns,p99_total_ns\n";
        run_pairs(false, rng);
        run_pairs(true, rng);
        std::cout.flush();
        if (!std::cout) {
            throw std::runtime_error("could not write development trial rows");
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
