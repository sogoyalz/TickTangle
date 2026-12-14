#include "ticktangle/order_book.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {

using namespace ticktangle;
using Clock = std::chrono::steady_clock;
using Nanoseconds = std::chrono::duration<double, std::nano>;

constexpr std::array types{'A', 'F', 'E', 'C', 'X', 'D', 'U'};
constexpr std::size_t jobs_per_block = 512;
constexpr std::size_t repetitions = 9;

OrderDelta add(std::uint16_t locate, std::uint64_t id, std::uint32_t price,
               OrderSide side = OrderSide::buy, bool attributed = false) {
    return {{static_cast<std::uint8_t>(attributed ? 'F' : 'A'), locate, 0, 0},
            AddOrder{id, side, 32, {}, price, attributed ? std::optional{std::array{'T','E','S','T'}}
                                                        : std::nullopt}};
}

OrderDelta update(char type, std::uint16_t locate, std::uint64_t id) {
    const ItchHeader header{static_cast<std::uint8_t>(type), locate, 0, 0};
    switch (type) {
    case 'A': return add(locate, id, 101);
    case 'F': return add(locate, id, 101, OrderSide::buy, true);
    case 'E': return {header, ExecuteOrder{id, 4, id, std::nullopt}};
    case 'C': return {header, ExecuteOrder{id, 8, id, ExecutionDetails{false, 107}}};
    case 'X': return {header, CancelOrder{id, 2}};
    case 'D': return {header, DeleteOrder{id}};
    case 'U': return {header, ReplaceOrder{id, id + 1, 16, 102}};
    default: throw std::logic_error("unsupported synthetic update");
    }
}

struct Block {
    std::vector<OrderBook> books;
    std::vector<OrderDelta> jobs;
    std::array<std::size_t, types.size()> mix{};
    std::size_t initialized_orders = 0;

    explicit Block(std::uint16_t symbols) {
        for (std::uint16_t locate = 1; locate <= symbols; ++locate) {
            books.emplace_back(locate);
            books.back().apply(add(locate, 1, 100));
            books.back().apply(add(locate, 2, 110, OrderSide::sell));
            initialized_orders += 2;
        }
    }

    void append(char type, std::uint16_t locate, std::uint64_t id) {
        jobs.push_back(update(type, locate, id));
        ++mix[static_cast<std::size_t>(std::ranges::find(types, type) - types.begin())];
    }
};

Block make_block(std::uint16_t symbols, char type, std::size_t offset) {
    Block block(symbols);
    for (std::size_t index = 0; index < jobs_per_block; ++index) {
        const auto locate = static_cast<std::uint16_t>(1 + (index + offset) % symbols);
        const auto id = 16 + index * 4;
        if (type == 'M') {
            // The holdout alternates add variants and includes two order lifecycles.
            block.append(index % 3 == 0 ? 'F' : 'A', locate, id);
            block.append('E', locate, id);
            block.append('C', locate, id);
            if (index % 2 == 0) {
                block.append('X', locate, id);
                block.append('U', locate, id);
                block.append('D', locate, id + 1);
            } else {
                block.append('D', locate, id);
            }
        } else {
            if (type != 'A' && type != 'F') {
                block.books[locate - 1].apply(add(locate, id, 101));
                ++block.initialized_orders;
            }
            block.append(type, locate, id);
        }
    }
    return block;
}

struct Measurement {
    double empty_ns;
    double active_ns;
    std::uint64_t visibility_sum;
};

Measurement measure(Block& block) {
    // Keep dispatch and mutation timed, with one top-of-book check per update.
    std::uint64_t empty_sum = 0;
    const auto empty_start = Clock::now();
    for (const auto& job : block.jobs) {
        empty_sum += job.header.stock_locate;
    }
    const auto empty_end = Clock::now();

    std::uint64_t visible = 0;
    const auto active_start = Clock::now();
    for (const auto& job : block.jobs) {
        auto& book = block.books[job.header.stock_locate - 1];
        book.apply(job);
        visible += book.bids().rbegin()->first + book.asks().begin()->first;
    }
    const auto active_end = Clock::now();
    if (empty_sum == 0) {
        throw std::logic_error("empty calibration loop did not traverse the input");
    }
    return {Nanoseconds(empty_end - empty_start).count(),
            Nanoseconds(active_end - active_start).count(), visible};
}

void verify(const Block& block, char type, std::size_t offset, std::uint64_t observed) {
    std::uint64_t expected_visibility = 0;
    std::vector<std::uint64_t> extra_qty(block.books.size());
    for (std::size_t index = 0; index < jobs_per_block; ++index) {
        const auto symbol = (index + offset) % block.books.size();
        const bool last_for_symbol = index + block.books.size() >= jobs_per_block;
        switch (type) {
        case 'A': case 'F': extra_qty[symbol] += 32; expected_visibility += 211; break;
        case 'E': extra_qty[symbol] += 28; expected_visibility += 211; break;
        case 'C': extra_qty[symbol] += 24; expected_visibility += 211; break;
        case 'X': extra_qty[symbol] += 30; expected_visibility += 211; break;
        case 'D': expected_visibility += last_for_symbol ? 210 : 211; break;
        case 'U': extra_qty[symbol] += 16; expected_visibility += 212; break;
        case 'M': expected_visibility += index % 2 == 0 ? 1266 : 843; break;
        default: throw std::logic_error("unsupported calibration verification");
        }
    }
    if (observed != expected_visibility) {
        throw std::logic_error("calibration visibility checksum disagrees with fixture");
    }
    for (std::size_t symbol = 0; symbol < block.books.size(); ++symbol) {
        OrderBook::Levels expected_bids{{100, 32}};
        if (extra_qty[symbol]) {
            expected_bids.emplace(type == 'U' ? 102 : 101, extra_qty[symbol]);
        }
        if (block.books[symbol].bids() != expected_bids ||
            block.books[symbol].asks() != OrderBook::Levels{{110, 32}}) {
            throw std::logic_error("calibration final price levels disagree with fixture");
        }
    }
}

double median(std::vector<double>& samples) {
    std::ranges::sort(samples);
    return samples[samples.size() / 2];
}

double clock_min_step() {
    double minimum = std::numeric_limits<double>::infinity();
    auto previous = Clock::now();
    for (std::size_t read = 0; read < 4096; ++read) {
        const auto now = Clock::now();
        if (now > previous) {
            minimum = std::min(minimum, Nanoseconds(now - previous).count());
        }
        previous = now;
    }
    return std::isfinite(minimum) ? minimum : 0;
}

double sample(std::uint16_t symbols, char type, double clock_step_ns,
              const std::array<double, types.size()>& fitted) {
    std::vector<double> active, empty;
    std::size_t jobs = 0;
    std::size_t initialized_orders = 0;
    std::array<std::size_t, types.size()> mix{};
    for (std::size_t run = 0; run <= repetitions; ++run) {
        auto block = make_block(symbols, type, run);
        const auto measurement = measure(block);
        verify(block, type, run, measurement.visibility_sum);
        if (run == 0) {
            continue; // Warm-up is checked and excluded.
        }
        jobs = block.jobs.size();
        initialized_orders = block.initialized_orders;
        mix = block.mix;
        active.push_back(measurement.active_ns);
        empty.push_back(measurement.empty_ns);
    }
    const double observed = median(active);
    std::cout << (type == 'M' ? "holdout" : "train") << ',' << symbols << ',' << type
              << ',' << jobs << ',' << initialized_orders << ',' << repetitions
              << ',' << clock_step_ns << ',' << median(empty) << ',' << active.front() << ',' << observed
              << ',' << active.back() << ',' << observed / jobs;
    double predicted = 0;
    for (std::size_t index = 0; index < types.size(); ++index) {
        std::cout << ',' << mix[index];
        predicted += fitted[index] * mix[index];
    }
    if (type == 'M') {
        if (observed > 0 && predicted > 0) {
            const double error = std::abs(predicted - observed) / observed;
            std::cout << ',' << predicted << ',' << error
                      << ',' << (error <= 0.20 ? "within" : "outside");
        } else {
            std::cout << ",,,unresolved";
        }
    } else {
        std::cout << ",,,";
    }
    std::cout << '\n';
    return observed / jobs;
}

} // namespace

int main() {
    try {
        static_assert(Clock::is_steady);
        const double clock_step_ns = clock_min_step();
        std::cout << std::setprecision(17)
                  << "split,symbols,type,jobs,initialized_orders,samples,clock_min_step_ns,empty_median_ns,"
                     "active_min_ns,active_median_ns,active_max_ns,median_ns_per_job,"
                     "A,F,E,C,X,D,U,predicted_ns,relative_error,synthetic_20pct_check\n";
        for (const std::uint16_t symbols : {1, 64}) {
            std::array<double, types.size()> fitted{};
            for (std::size_t index = 0; index < types.size(); ++index) {
                fitted[index] = sample(symbols, types[index], clock_step_ns, fitted);
            }
            sample(symbols, 'M', clock_step_ns, fitted);
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
