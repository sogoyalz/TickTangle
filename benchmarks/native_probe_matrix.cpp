// Development fixture only. Labels are joined in Python after workers finish.
#include "ticktangle/paced_replay.hpp"

#include <algorithm>
#include <array>
#include <charconv>
#include <fstream>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string_view>
#include <utility>

namespace {

using namespace ticktangle;
using Books = std::map<std::uint16_t, OrderBook>;
using Owners = std::array<std::size_t, 5>;

constexpr std::array<Owners, 2> maps{{{0, 0, 0, 1, 1}, {0, 0, 1, 0, 1}}};
constexpr std::uint64_t begin = 8'000'000;
constexpr ReplayWindow measurement{begin, 24'000'000};
constexpr std::size_t limit = 65536;

bool same_books(const Books& a, const Books& b) {
    return a.size() == b.size() && std::ranges::all_of(a, [&](const auto& pair) {
        const auto& [id, book] = pair;
        const auto it = b.find(id);
        return it != b.end() && book.orders() == it->second.orders() &&
               book.bids() == it->second.bids() && book.asks() == it->second.asks();
    });
}

Books serial_prefix(const InitializedReplayWindow& w, std::size_t count) {
    auto books = w.initial_books;
    for (const auto& job : std::span(w.jobs).first(count)) {
        books.at(job.delta.header.stock_locate).apply(job.delta);
    }
    return books;
}

std::array<InitializedReplayWindow, 2> checked_windows(const char* path, const Owners& owners) {
    const auto prepare = [&](std::uint64_t length) {
        std::ifstream file(path, std::ios::binary);
        if (!file) throw std::runtime_error("cannot read fixture");
        return prepare_native_replay_window(file, begin - length, measurement, owners, 2, 300, limit);
    };
    auto short_run = prepare(2'000'000);
    auto doubled = prepare(4'000'000);
    if (!short_run.modeled_prefix_converged() || !doubled.modeled_prefix_converged() ||
        !same_books(serial_prefix(short_run, short_run.first_measured_job),
                    serial_prefix(doubled, doubled.first_measured_job))) {
        throw std::runtime_error("warm-up backlog or state did not converge");
    }
    return {std::move(short_run), std::move(doubled)};
}

std::string_view status(const PacedReplayResult& result, bool matched) {
    if (!result.failure) {
        if (!result.valid()) return "incomplete";
        return matched ? "ok" : "state_mismatch";
    }
    switch (result.failure->reason) {
    case PacedReplayFailureReason::ring_full: return "ring_full";
    case PacedReplayFailureReason::worker_error: return "worker_error";
    case PacedReplayFailureReason::invalid_timestamp: return "invalid_timestamp";
    case PacedReplayFailureReason::timestamp_capacity: return "timestamp_capacity";
    case PacedReplayFailureReason::missing_completion: return "missing_completion";
    }
    throw std::logic_error("unknown failure");
}

void run(const InitializedReplayWindow& w, const Books& expected, NativeTrialOptions options,
         std::size_t pair, int position, int arm, std::size_t capacity) {
    const auto r = run_paced_replay(w, capacity, limit, options);
    const auto matched = same_books(r.final_books, options.null_consumer ? w.initial_books : expected);
    std::cout << "trial," << pair << ',' << position << ',' << arm << ',' << options.paced << ','
              << options.null_consumer << ',' << options.probe_stride << ',' << status(r, matched)
              << ',' << matched << ',' << r.planned_jobs << ',' << r.attempted_jobs << ','
              << r.published_jobs << ',' << r.completed_jobs << ',' << r.elapsed_ns << ','
              << r.attempts.size() << ',' << w.first_measured_job << ','
              << w.jobs.front().delta.header.timestamp_ns << ',';
    if (r.failure && r.failure->job_index) std::cout << *r.failure->job_index;
    std::cout << '\n';
    for (std::size_t i = 0; i < r.attempts.size(); ++i) {
        const auto& stamp = r.attempts[i];
        const auto index = options.probe_stride == 1 ? i : r.sampled_indexes[i];
        const auto& job = w.jobs[index];
        std::cout << "probe," << index << ',' << job.ordinal << ',' << job.worker << ','
                  << stamp.due_ns << ',' << stamp.attempt_ns << ',' << stamp.before_publish_ns << ',';
        if (stamp.worker_start_ns) std::cout << *stamp.worker_start_ns;
        std::cout << ',';
        if (stamp.worker_finish_ns) std::cout << *stamp.worker_finish_ns;
        std::cout << '\n';
    }
    std::cout.flush();
    if (!std::cout) throw std::runtime_error("could not publish complete probe trial");
}

// Separate diagnostic. Preserve the primary matrix and its mixed probe modes.
// Position describes the order of the two history lengths within one arm.
void compare_prefixes(const char* path, std::string_view order, std::size_t capacity) {
    const std::array windows{checked_windows(path, maps[0]), checked_windows(path, maps[1])};
    const auto& first = windows[0][0];
    const auto boundary = serial_prefix(first, first.first_measured_job);
    const auto terminal = serial_prefix(first, first.jobs.size());
    for (const auto& by_length : windows) {
        for (const auto& w : by_length) {
            if (!same_books(boundary, serial_prefix(w, w.first_measured_job)) ||
                !same_books(terminal, serial_prefix(w, w.jobs.size()))) {
                throw std::runtime_error("prefix comparison changed serial state");
            }
        }
    }
    for (std::size_t pair = 0; pair <= order.size(); ++pair) {
        const int long_first = pair ? order[pair - 1] - '0' : 0;
        for (int lane : {0, 1}) {
            const int arm = lane ^ static_cast<int>(pair % 2);
            for (int position : {0, 1}) {
                const int length = long_first ^ arm ^ position;
                const auto& w = windows[arm][length];
                std::cout << "prefix," << length;
                for (const auto& backlog : w.backlog_at_measurement) {
                    std::cout << ',' << backlog.full_prefix_ns << ',' << backlog.warmup_only_ns;
                }
                std::cout << '\n';
                run(w, terminal, {1, true, false}, pair, position, arm, capacity);
            }
        }
    }
}

std::size_t positive(std::string_view arg) {
    std::size_t n{};
    const auto end = arg.data() + arg.size();
    const auto parsed = std::from_chars(arg.data(), end, n);
    if (parsed.ec != std::errc{} || parsed.ptr != end || !n || n > limit) {
        throw std::invalid_argument("invalid trial size");
    }
    return n;
}
} // namespace

int main(int argc, char** argv) {
    try {
        const bool prefixes = argc == 6 && std::string_view(argv[5]) == "--prefix";
        if (argc != 5 && !prefixes) throw std::invalid_argument("expected synthetic archive, even pair count, capacity and order");
        const auto pairs = positive(argv[2]);
        const auto capacity = positive(argv[3]);
        if (pairs % 2 || pairs > 100) throw std::invalid_argument("use 2 to 100 even pairs");
        const std::string_view order(argv[4]);
        if (order.size() != pairs || std::ranges::count(order, '0') != static_cast<int>(pairs / 2) ||
            std::ranges::count(order, '1') != static_cast<int>(pairs / 2)) {
            throw std::invalid_argument("unbalanced pair order");
        }
        if (prefixes) {
            compare_prefixes(argv[1], order, capacity);
            return 0;
        }
        const std::array windows{std::move(checked_windows(argv[1], maps[0])[0]),
                                 std::move(checked_windows(argv[1], maps[1])[0])};
        const auto serial = serial_prefix(windows[0], windows[0].jobs.size());
        if (!same_books(serial, serial_prefix(windows[1], windows[1].jobs.size()))) {
            throw std::logic_error("inconsistent serial reference");
        }
        std::vector<NativeTrialOptions> modes;
        for (bool paced : {true, false}) {
            for (bool null_consumer : {false, true}) {
                for (auto stride : {0u, 16u, 1u}) modes.push_back({stride, paced, null_consumer});
            }
        }
        std::mt19937 rng(1729);
        for (std::size_t pair = 0; pair <= pairs; ++pair) {
            std::ranges::shuffle(modes, rng);
            for (const auto mode : modes) {
                const int first = pair ? order[pair - 1] - '0' : 0;
                for (int pos : {0, 1}) {
                    const auto arm = first ^ pos;
                    run(windows[arm], serial, mode, pair, pos, arm, capacity);
                }
            }
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
