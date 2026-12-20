#include "ticktangle/measurement_clock.hpp"
#include "ticktangle/native_replay_window.hpp"

#include <algorithm>
#include <array>
#include <charconv>
#include <chrono>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {

using namespace ticktangle;
using Clock = ticktangle::MeasurementClock;
using Nanoseconds = std::chrono::duration<double, std::nano>;

constexpr std::size_t repetitions = 9;
constexpr std::size_t locate_count = 65'536;
constexpr std::array types{'A', 'F', 'E', 'C', 'X', 'D', 'U'};

template <typename Integer>
Integer read_integer(std::string_view text) {
    Integer value{};
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value);
    if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size()) {
        throw std::invalid_argument("archive calibration arguments must be unsigned integers");
    }
    return value;
}

std::uint64_t displayed_prices(const OrderBook& book) {
    const auto& bids = book.bids();
    const auto& asks = book.asks();
    return static_cast<std::uint64_t>(bids.empty() ? 0 : bids.rbegin()->first) +
           (asks.empty() ? 0 : asks.begin()->first);
}

void time_block(std::map<std::uint16_t, OrderBook>& books, std::span<const NativeReplayJob> jobs) {
    std::vector<std::size_t> slot(locate_count, locate_count);
    std::vector<std::uint16_t> locates;
    std::vector<OrderBook> initial;
    std::array<std::size_t, types.size()> mix{};
    std::size_t initialized_orders = 0;
    std::uint64_t expected_visibility = 0;
    for (const auto& job : jobs) {
        const auto locate = job.delta.header.stock_locate;
        auto& book = books.at(locate);
        if (slot[locate] == locate_count) {
            slot[locate] = initial.size();
            locates.push_back(locate);
            initial.push_back(book);
            initialized_orders += book.orders().size();
        }
        const auto type = std::ranges::find(types, static_cast<char>(job.delta.header.message_type));
        if (type == types.end()) {
            throw std::logic_error("unexpected update in archive calibration block");
        }
        ++mix[static_cast<std::size_t>(type - types.begin())];
        book.apply(job.delta);
        expected_visibility += displayed_prices(book);
    }

    std::array<double, repetitions> active{}, empty{};
    for (std::size_t run = 0; run <= repetitions; ++run) {
        auto clones = initial;
        std::uint64_t seen = 0;
        const auto empty_start = Clock::now();
        for (const auto& job : jobs) {
            seen += job.delta.header.stock_locate;
        }
        const auto empty_end = Clock::now();
        std::uint64_t visibility = 0;
        const auto active_start = Clock::now();
        for (const auto& job : jobs) {
            auto& book = clones[slot[job.delta.header.stock_locate]];
            book.apply(job.delta);
            visibility += displayed_prices(book);
        }
        const auto active_end = Clock::now();
        if (seen == 0 || visibility != expected_visibility) {
            throw std::logic_error("archive calibration visibility disagrees with serial replay");
        }
        for (std::size_t i = 0; i < locates.size(); ++i) {
            const auto& expected = books.at(locates[i]);
            if (clones[i].orders() != expected.orders() || clones[i].bids() != expected.bids() ||
                clones[i].asks() != expected.asks()) {
                throw std::logic_error("archive calibration book disagrees with serial replay");
            }
        }
        if (run != 0) {
            empty[run - 1] = Nanoseconds(empty_end - empty_start).count();
            active[run - 1] = Nanoseconds(active_end - active_start).count();
        }
    }
    std::ranges::sort(active);
    std::ranges::sort(empty);
    std::cout << jobs.front().ordinal << ',' << jobs.back().ordinal << ',' << jobs.size() << ','
              << locates.size() << ',' << initialized_orders << ',' << repetitions << ','
              << active.front() << ',' << active[repetitions / 2] << ',' << active.back() << ','
              << empty[repetitions / 2];
    for (const auto count : mix) {
        std::cout << ',' << count;
    }
    std::cout << '\n';
}

} // namespace

int main(int argc, char** argv) {
    try {
        if (argc != 5) {
            throw std::invalid_argument("usage: native_archive_timing BEGIN_NS END_NS MAX_JOBS BLOCK_JOBS < archive.gz");
        }
        const auto begin = read_integer<std::uint64_t>(argv[1]);
        const auto end = read_integer<std::uint64_t>(argv[2]);
        const auto max_jobs = read_integer<std::size_t>(argv[3]);
        const auto block_jobs = read_integer<std::size_t>(argv[4]);
        if (block_jobs == 0 || block_jobs > max_jobs) {
            throw std::invalid_argument("BLOCK_JOBS must be positive and at most MAX_JOBS");
        }
        std::ios::sync_with_stdio(false);
        const std::vector<std::size_t> owners(locate_count, 0);
        auto window = prepare_native_replay_window(std::cin, begin, {begin, end}, owners, 1, 1, max_jobs);
        std::cout << std::setprecision(17)
                  << "first_ordinal,last_ordinal,jobs,symbols,initialized_orders,samples,"
                     "active_min_ns,active_median_ns,active_max_ns,empty_median_ns,A,F,E,C,X,D,U\n";
        std::span<const NativeReplayJob> pending{window.jobs};
        while (!pending.empty()) {
            const auto count = std::min(pending.size(), block_jobs);
            time_block(window.initial_books, pending.first(count));
            pending = pending.subspan(count);
        }
        std::cout.flush();
        if (!std::cout) {
            throw std::runtime_error("could not write archive calibration rows");
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
