#include "ticktangle/measurement_clock.hpp"
#include "ticktangle/order_book.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <limits>
#include <numeric>
#include <random>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {

using namespace ticktangle;
using Clock = ticktangle::MeasurementClock;
using Nanoseconds = std::chrono::duration<double, std::nano>;

constexpr std::array types{'A', 'F', 'E', 'C', 'X', 'D', 'U'};
constexpr std::size_t training_cycles = 2'048;
constexpr std::size_t holdout_cycles = 512;
constexpr std::size_t feature_count = 5;
constexpr std::size_t design_count = 1 << feature_count;
constexpr std::size_t repetitions = 9;
using Costs = std::array<double, 6>;

enum class Mix { training, original_holdout, alternate_holdout };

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
    std::uint64_t expected_visibility = 0;

    explicit Block(std::uint16_t symbols) {
        for (std::uint16_t locate = 1; locate <= symbols; ++locate) {
            books.emplace_back(locate);
            books.back().apply(add(locate, 1, 100));
            books.back().apply(add(locate, 2, 110, OrderSide::sell));
        }
    }

    void append(char type, std::uint16_t locate, std::uint64_t id) {
        const auto found = std::ranges::find(types, type);
        if (found == types.end()) throw std::logic_error("unknown timing category");
        const auto index = static_cast<std::size_t>(found - types.begin());
        jobs.push_back(update(type, locate, id));
        ++mix.at(index);
        // Every lifecycle returns to the same two standing price levels.
        expected_visibility += type == 'D' ? 210 : type == 'U' ? 212 : 211;
    }
};

std::array<bool, feature_count> lifecycle(Mix mix, std::size_t design, std::size_t index, std::size_t offset) {
    if (mix == Mix::original_holdout) {
        const auto long_cycle = index % 2 == 0;
        return {index % 3 == 0, true, true, long_cycle, long_cycle};
    }
    if (mix == Mix::alternate_holdout) {
        return {index % 5 < 3, index % 4 == 0, index % 3 != 0, index % 5 == 1, index % 4 < 3};
    }

    // Every two-bit group has four equally frequent values. Each design
    // independently moves its feature between 25% and 75% of lifecycles.
    const auto phase = (index * 405 + offset * 113) % 1024;
    std::array<bool, feature_count> features{};
    for (std::size_t feature = 0; feature < feature_count; ++feature) {
        const auto levels = (design & (1 << feature)) ? 3U : 1U;
        features[feature] = ((phase >> (2 * feature)) & 3U) < levels;
    }
    return features;
}

Block make_block(std::uint16_t symbols, Mix mix, std::size_t design, std::size_t offset) {
    Block block(symbols);
    const auto cycles = mix == Mix::training ? training_cycles : holdout_cycles;
    block.jobs.reserve(7 * cycles);
    for (std::size_t index = 0; index < cycles; ++index) {
        const auto rotation = mix == Mix::training ? index / symbols : 0;
        const auto locate = static_cast<std::uint16_t>(1 + (index + offset + rotation) % symbols);
        const auto id = 16 + index * 4;
        const auto [attributed, execution, priced_execution, cancel, replace] = lifecycle(mix, design, index, offset);
        block.append(attributed ? 'F' : 'A', locate, id);
        if (execution) {
            block.append('E', locate, id);
        }
        if (priced_execution) {
            block.append('C', locate, id);
        }
        if (cancel) {
            block.append('X', locate, id);
        }
        if (replace) {
            block.append('U', locate, id);
        }
        block.append('D', locate, id + replace);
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

void verify(const Block& block, std::uint64_t observed) {
    if (observed != block.expected_visibility) {
        throw std::logic_error("calibration visibility checksum disagrees with fixture");
    }
    const OrderBook::Levels expected_bids{{100, 32}}, expected_asks{{110, 32}};
    const OrderBook::Orders expected_orders{{1, {OrderSide::buy, 100, 32}}, {2, {OrderSide::sell, 110, 32}}};
    for (const auto& book : block.books) {
        if (book.bids() != expected_bids || book.asks() != expected_asks || book.orders() != expected_orders) {
            throw std::logic_error("calibration final book disagrees with fixture");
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

// Each closed lifecycle has one add and one delete. The data identifies
// their combined costs, while F versus A and the intermediate updates vary.
Costs fit_costs(const std::array<double, design_count>& training) {
    std::array<double, feature_count> effects{};
    double average = 0;
    for (std::size_t design = 0; design < training.size(); ++design) {
        const auto per_cycle = training[design] / training_cycles;
        average += per_cycle;
        for (std::size_t feature = 0; feature < effects.size(); ++feature) {
            effects[feature] += (design & (1 << feature)) ? per_cycle : -per_cycle;
        }
    }
    average /= design_count;
    for (auto& effect : effects) {
        // The high and low shares differ by 0.5. Both have equal exposure.
        effect *= 4.0 / design_count;
        average -= 0.5 * effect;
    }
    return {average, average + effects[0], effects[1], effects[2], effects[3], effects[4]};
}

double sample(std::uint16_t symbols, Mix workload, std::size_t design, double clock_step_ns,
              const Costs& fitted = {}) {
    std::vector<double> active, empty;
    std::size_t jobs = 0;
    std::array<std::size_t, types.size()> mix{};
    for (std::size_t run = 0; run <= repetitions; ++run) {
        auto block = make_block(symbols, workload, design, run);
        const auto measurement = measure(block);
        verify(block, measurement.visibility_sum);
        if (run == 0) {
            continue;
        }
        jobs = block.jobs.size();
        mix = block.mix;
        active.push_back(measurement.active_ns);
        empty.push_back(measurement.empty_ns);
    }
    const double observed = median(active);
    const bool training = workload == Mix::training;
    const auto type = training ? 'T' : workload == Mix::original_holdout ? 'M' : 'V';
    std::cout << (training ? "train" : "holdout") << ',' << symbols << ',' << type
              << ',' << jobs << ',' << 2 * symbols << ',' << repetitions
              << ',' << clock_step_ns << ',' << median(empty) << ',' << active.front() << ',' << observed
              << ',' << active.back() << ',' << observed / jobs;
    for (const auto count : mix) {
        std::cout << ',' << count;
    }
    if (training) {
        std::cout << ",,," << ',' << design << ",,,,,,";
    } else {
        const auto predicted = fitted[0] * mix[0] + fitted[1] * mix[1] + fitted[2] * mix[2] +
                               fitted[3] * mix[3] + fitted[4] * mix[4] + fitted[5] * mix[6];
        const bool plausible = std::ranges::all_of(fitted, [](double cost) { return std::isfinite(cost) && cost > 0; });
        if (std::isfinite(observed) && observed > 0 && plausible && std::isfinite(predicted)) {
            const double error = std::abs(predicted - observed) / observed;
            std::cout << ',' << predicted << ',' << error
                      << ',' << (error <= 0.20 ? "within" : "outside");
        } else {
            std::cout << ",,,unresolved";
        }
        std::cout << ',';
        for (const auto cost : fitted) {
            std::cout << ',' << cost;
        }
    }
    std::cout << '\n';
    return observed;
}

} // namespace

int main(int argc, char** argv) {
    try {
        static_assert(Clock::is_steady);
        const std::string_view option = argc > 1 ? argv[1] : "";
        const bool plan = option == "--training-plan";
        const bool reverse = option == "--reverse-training";
        if (argc != 1 && (argc != 2 || (!plan && !reverse))) {
            throw std::invalid_argument("usage: native_timing [--training-plan|--reverse-training]");
        }
        const double clock_step_ns = clock_min_step();
        if (!plan) {
            std::cout << std::setprecision(17)
                  << "split,symbols,type,jobs,initialized_orders,samples,clock_min_step_ns,empty_median_ns,"
                     "active_min_ns,active_median_ns,active_max_ns,median_ns_per_job,"
                     "A,F,E,C,X,D,U,predicted_ns,relative_error,synthetic_20pct_check,"
                     "training_design,A_plus_D_ns,F_plus_D_ns,E_ns,C_ns,X_ns,U_ns\n";
        }
        std::mt19937 random(1729);
        for (const std::uint16_t symbols : {1, 64}) {
            std::array<std::size_t, design_count> designs;
            std::iota(designs.begin(), designs.end(), std::size_t{0});
            std::ranges::shuffle(designs, random);
            if (plan) {
                std::cout << symbols;
                for (const auto design : designs) {
                    std::cout << ',' << design;
                }
                std::cout << '\n';
                continue;
            }
            if (reverse) {
                std::ranges::reverse(designs);
            }
            std::array<double, design_count> measured{};
            for (const auto design : designs) {
                measured[design] = sample(symbols, Mix::training, design, clock_step_ns);
            }
            const auto fitted = fit_costs(measured);
            sample(symbols, Mix::original_holdout, 0, clock_step_ns, fitted);
            sample(symbols, Mix::alternate_holdout, 0, clock_step_ns, fitted);
        }
        std::cout.flush();
        if (!std::cout) {
            throw std::runtime_error("could not write synthetic calibration rows");
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
