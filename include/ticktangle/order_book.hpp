#pragma once

#include "ticktangle/order_delta.hpp"

#include <map>
#include <unordered_map>

namespace ticktangle {

struct LiveOrder {
    OrderSide side;
    std::uint32_t price_ticks;
    std::uint32_t shares_qty;

    bool operator==(const LiveOrder&) const = default;
};

class OrderBook {
public:
    using Orders = std::unordered_map<std::uint64_t, LiveOrder>;
    using Levels = std::map<std::uint32_t, std::uint64_t>;

    explicit OrderBook(std::uint16_t stock_locate) : stock_locate_(stock_locate) {}

    // Apply one decoded update for this instrument. Rejected updates leave
    // the book unchanged. Execution print fields do not affect resting levels.
    void apply(const OrderDelta& delta);

    [[nodiscard]] const Orders& orders() const noexcept { return orders_; }
    [[nodiscard]] const Levels& bids() const noexcept { return bids_; }
    [[nodiscard]] const Levels& asks() const noexcept { return asks_; }

private:
    void add(std::uint64_t id, LiveOrder order);
    void reduce(std::uint64_t id, std::uint32_t quantity);
    void remove(Orders::iterator order);
    void replace(const ReplaceOrder& update);
    [[nodiscard]] Orders::iterator require_order(std::uint64_t id);
    [[nodiscard]] Levels& levels(OrderSide side);
    void debit_level(const LiveOrder& order, std::uint32_t quantity);

    std::uint16_t stock_locate_;
    Orders orders_;
    Levels bids_;
    Levels asks_;
};

} // namespace ticktangle
