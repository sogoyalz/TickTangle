#include "ticktangle/framing.hpp"
#include "ticktangle/order_book.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <stdexcept>
#include <vector>

int main() {
    ticktangle::OrderBook book(1);
    ticktangle::FrameReader reader;
    const ticktangle::FrameReader::Sink apply = [&](auto body) {
        const auto delta = ticktangle::decode_order_delta(body);
        try {
            book.apply(delta);
            std::cout << "ok";
        } catch (const std::invalid_argument&) {
            std::cout << "reject";
        }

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
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
