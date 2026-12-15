#include "ticktangle/quote_lifetimes.hpp"

#include <array>
#include <charconv>
#include <iostream>
#include <limits>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

namespace {

using namespace ticktangle;
constexpr std::uint16_t locate = 1;

struct Row {
    std::int64_t timestamp;
    char action;
    std::int64_t order_date;
    std::int64_t order_id;
    int side;
    std::int64_t price;
    int price_level;
    std::int64_t volume;
};

std::uint64_t window_time(std::string_view value) {
    std::uint64_t time = 0;
    const auto end = value.data() + value.size();
    const auto [parsed, error] = std::from_chars(value.data(), end, time);
    if (error != std::errc{} || parsed != end) {
        throw std::invalid_argument("invalid analysis window timestamp");
    }
    return time;
}

Row parse_row(const std::string& line) {
    std::istringstream input(line);
    Row row{};
    if (!(input >> row.timestamp >> row.action >> row.order_date >> row.order_id >>
          row.side >> row.price >> row.price_level >> row.volume) ||
        !(input >> std::ws).eof() || row.timestamp < 0) {
        throw std::invalid_argument("invalid normalized Warsaw order row");
    }
    return row;
}

std::uint32_t price_ticks(std::int64_t price, int level) {
    constexpr std::array<std::uint32_t, 5> multipliers{10'000, 1'000, 100, 10, 1};
    if (level < 0 || level >= static_cast<int>(multipliers.size()) || price < 0 ||
        static_cast<std::uint64_t>(price) > std::numeric_limits<std::uint32_t>::max() / multipliers[level]) {
        throw std::invalid_argument("invalid Warsaw price or decimal scale");
    }
    return static_cast<std::uint32_t>(price) * multipliers[level];
}

OrderSide order_side(int side) {
    if (side == 1) {
        return OrderSide::buy;
    }
    if (side == 2 || side == 5) {
        return OrderSide::sell;
    }
    throw std::invalid_argument("invalid Warsaw order side");
}

class WarsawBook {
public:
    void apply(const Row& row, std::uint64_t time) {
        if (row.action == 'F') {
            book_ = OrderBook{locate};
            ids_.clear();
            return;
        }
        if (row.order_date < 0 || row.order_id < 0) {
            throw std::invalid_argument("invalid Warsaw order identity");
        }
        const auto key = std::pair{row.order_date, row.order_id};
        const auto entry = ids_.find(key);
        const bool known = entry != ids_.end();
        const ItchHeader header{0, locate, 0, time};
        if (row.action == 'D') {
            if (!known) {
                throw std::invalid_argument("delete references an unknown Warsaw order");
            }
            book_.apply({header, DeleteOrder{entry->second}});
            ids_.erase(entry);
            return;
        }

        if (row.action != 'A' && row.action != 'M' && row.action != 'Y') {
            throw std::invalid_argument("unsupported Warsaw order action");
        }
        if ((row.action == 'A' && known) || (row.action == 'M' && !known)) {
            throw std::invalid_argument("Warsaw add or modification disagrees with live order identity");
        }
        const auto* previous = known ? &book_.orders().at(entry->second) : nullptr;
        const auto side = previous && row.side == -1 ? previous->side : order_side(row.side);
        const auto price = previous && row.price == -1 ? previous->price_ticks : price_ticks(row.price, row.price_level);
        const auto volume = previous && row.volume == -1 ? previous->shares_qty : row.volume;
        if (volume <= 0 || volume > std::numeric_limits<std::uint32_t>::max()) {
            throw std::invalid_argument("invalid Warsaw displayed volume");
        }
        const auto shares = static_cast<std::uint32_t>(volume);
        const auto id = ++next_id_;
        if (previous) {
            if (side != previous->side) {
                throw std::invalid_argument("Warsaw replacement changes the side of a live order");
            }
            book_.apply({header, ReplaceOrder{entry->second, id, shares, price}});
            entry->second = id;
        } else {
            book_.apply({header, AddOrder{id, side, shares, {}, price, std::nullopt}});
            ids_.emplace(key, id);
        }
    }

    void observe(QuoteLifetimes& quotes, QuoteStamp stamp) const {
        if (book_.bids().contains(0) || book_.asks().contains(0)) {
            quotes.exclude(stamp, QuoteBoundary::zero_price);
        } else {
            quotes.observe(stamp, book_);
        }
    }

private:
    OrderBook book_{locate};
    std::map<std::pair<std::int64_t, std::int64_t>, std::uint64_t> ids_;
    std::uint64_t next_id_ = 0;
};

std::string_view boundary_name(QuoteBoundary boundary) {
    if (boundary == QuoteBoundary::session_end) {
        return "window_end";
    }
    return quote_boundary_names.at(static_cast<std::size_t>(boundary));
}

void replay(std::uint64_t begin, std::uint64_t end, std::uint64_t& ordinal) {
    if (begin >= end) {
        throw std::invalid_argument("empty or reversed analysis window");
    }
    WarsawBook book;
    std::uint64_t eligible = 0;
    std::uint64_t censored = 0;
    QuoteLifetimes quotes([&](const QuoteVersion& version, QuoteTiming) {
        std::cout << "version\t" << version.barrier.ordinal << '\t' << version.barrier.time_ns << '\t'
                  << version.prices.bid_ticks << '\t' << version.prices.ask_ticks << '\t';
        if (version.successor) {
            ++eligible;
            std::cout << version.successor->ordinal << '\t' << version.successor->time_ns << '\t'
                      << version.lifetime_ns().value() << "\t-\n";
        } else {
            ++censored;
            std::cout << "-\t-\t-\t" << boundary_name(version.censor.value()) << '\n';
        }
    });
    quotes.set_trading({begin, 0}, true);
    std::uint64_t previous = 0;
    std::uint64_t window_updates = 0;
    for (std::string line; std::getline(std::cin, line);) {
        ++ordinal;
        const auto row = parse_row(line);
        const auto time = static_cast<std::uint64_t>(row.timestamp);
        if ((ordinal == 1 && (row.action != 'F' || time > begin)) || time < previous) {
            throw std::invalid_argument("missing initial reset or out-of-order Warsaw timestamp");
        }
        previous = time;
        book.apply(row, time);
        if (time >= begin && time < end) {
            if (row.action == 'F') {
                quotes.exclude({time, ordinal}, QuoteBoundary::book_reset);
            } else {
                ++window_updates;
                book.observe(quotes, {time, ordinal});
            }
        }
    }
    if (!std::cin.eof() || !window_updates || previous < end) {
        throw std::invalid_argument("Warsaw order rows do not cover the analysis window");
    }
    quotes.finish();
    for (std::size_t index = 0; index < quote_boundary_names.size(); ++index) {
        const auto boundary = static_cast<QuoteBoundary>(index);
        if (const auto count = quotes.exclusions(boundary); count != 0) {
            std::cout << "exclusion\t" << boundary_name(boundary) << '\t' << count << '\n';
        }
    }
    std::cout << "totals\t" << ordinal << '\t' << window_updates << '\t' << eligible << '\t' << censored << '\n';
    std::cout.flush();
    if (!std::cout) {
        throw std::runtime_error("could not write the Warsaw replay output");
    }
}

} // namespace

int main(int argc, char** argv) {
    if (argc != 3) {
        std::cerr << "Usage: warsaw_quote_replay WINDOW_START_NS WINDOW_END_NS\n";
        return 2;
    }
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::uint64_t ordinal = 0;
    try {
        replay(window_time(argv[1]), window_time(argv[2]), ordinal);
    } catch (const std::exception& error) {
        std::cerr << "Warsaw replay at source row " << ordinal << ": " << error.what() << '\n';
        return 1;
    }
    return 0;
}
