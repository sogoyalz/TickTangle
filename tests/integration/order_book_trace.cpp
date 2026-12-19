#include "ticktangle/framing.hpp"
#include "ticktangle/order_book.hpp"
#include "ticktangle/itch_message.hpp"
#include "ticktangle/session_registry.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {

void snapshot(const ticktangle::OrderBook& book) {
    std::vector<std::uint64_t> ids;
    for (const auto& entry : book.orders()) {
        ids.push_back(entry.first);
    }
    std::ranges::sort(ids);
    for (const auto id : ids) {
        const auto& order = book.orders().at(id);
        const char side = order.side == ticktangle::OrderSide::buy ? 'B' : 'S';
        std::cout << ' ' << id << ':' << side << ':' << order.price_ticks << ':' << order.shares_qty;
    }
    std::cout << " |";
    for (auto level = book.bids().rbegin(); level != book.bids().rend(); ++level) {
        std::cout << ' ' << level->first << ':' << level->second;
    }
    std::cout << " |";
    for (const auto& [price, quantity] : book.asks()) {
        std::cout << ' ' << price << ':' << quantity;
    }
    std::cout << '\n';
}

struct Prefix {
    ticktangle::SessionRegistry registry;
    std::map<std::uint16_t, ticktangle::OrderBook> books;
    std::uint64_t ordinal{}, mutations{}, previous{}, entries{};

    void apply(std::span<const std::byte> body) {
        using namespace ticktangle;
        const auto header = decode_itch_header(body);
        const auto layout = itch_message_layout(header.message_type);
        if (++ordinal > 320000 || body.size() != layout.body_bytes ||
            header.timestamp_ns < previous || registry.phase() == SessionPhase::closed ||
            (ordinal == 1 && header.message_type != 'S')) {
            throw std::runtime_error("invalid prefix frame");
        }
        previous = header.timestamp_ns;
        if (layout.kind == MessageKind::session_control) {
            registry.apply(body);
        } else if (layout.kind == MessageKind::order_delta) {
            const auto locate = header.stock_locate;
            const auto* instrument = registry.resolve(locate);
            if (!instrument) {
                throw std::runtime_error("unregistered order");
            }
            const auto delta = decode_order_delta(body);
            if (const auto* add = std::get_if<AddOrder>(&delta.update);
                add && !std::ranges::equal(add->padded_stock, instrument->padded_symbol)) {
                throw std::runtime_error("incorrect order stock");
            }
            auto& book = books.try_emplace(locate, locate).first->second;
            book.apply(delta);
            entries += book.orders().size() + book.bids().size() + book.asks().size();
            if (entries > 1000000) {
                throw std::runtime_error("prefix snapshot budget exceeded");
            }
            ++mutations;
            std::cout << ordinal << ' ' << locate << ' ' << header.message_type << ' '
                      << header.timestamp_ns << ' ' << instrument->padded_symbol << " ok";
            snapshot(book);
        }
    }
};

} // namespace

int main(int argc, char** argv) {
    if (argc > 2 || (argc == 2 && std::string_view(argv[1]) != "--prefix")) {
        return 2;
    }
    Prefix prefix;
    ticktangle::OrderBook book(1);
    ticktangle::FrameReader reader;
    const ticktangle::FrameReader::Sink apply = [&](auto body) {
        if (argc == 2) {
            prefix.apply(body);
            return;
        }
        const auto delta = ticktangle::decode_order_delta(body);
        try {
            book.apply(delta);
            std::cout << "ok";
        } catch (const std::invalid_argument&) {
            std::cout << "reject";
        }

        snapshot(book);
    };

    try {
        std::array<char, 257> buffer{};
        while (std::cin.read(buffer.data(), buffer.size()) || std::cin.gcount() > 0) {
            const auto count = static_cast<std::size_t>(std::cin.gcount());
            reader.consume(std::as_bytes(std::span{buffer}).first(count), apply);
        }
        if (std::cin.bad() || !std::cin.eof()) {
            throw std::runtime_error("could not read test trace");
        }
        reader.finish();
        if (argc == 2) {
            if (!prefix.mutations) {
                throw std::runtime_error("prefix contains no displayed updates");
            }
            std::cout << "end " << prefix.ordinal << ' ' << prefix.mutations << ' '
                      << prefix.books.size() << '\n';
        }
        if (!std::cout.flush()) {
            std::cerr << "could not write test trace\n";
            return 3;
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
