#include "ticktangle/order_book.hpp"

#include <limits>
#include <stdexcept>

namespace ticktangle {

void OrderBook::apply(const OrderDelta& delta) {
    if (delta.header.stock_locate != stock_locate_) {
        throw std::invalid_argument("order update belongs to another instrument");
    }

    if (const auto* update = std::get_if<AddOrder>(&delta.update)) {
        add(update->order_id, {update->side, update->limit_price_ticks, update->shares_qty});
    } else if (const auto* execution = std::get_if<ExecuteOrder>(&delta.update)) {
        reduce(execution->order_id, execution->executed_qty);
    } else if (const auto* cancel = std::get_if<CancelOrder>(&delta.update)) {
        reduce(cancel->order_id, cancel->canceled_qty);
    } else if (const auto* deletion = std::get_if<DeleteOrder>(&delta.update)) {
        remove(require_order(deletion->order_id));
    } else {
        replace(std::get<ReplaceOrder>(delta.update));
    }
}

OrderBook::Levels& OrderBook::levels(OrderSide side) {
    return side == OrderSide::buy ? bids_ : asks_;
}

OrderBook::Orders::iterator OrderBook::require_order(std::uint64_t id) {
    const auto order = orders_.find(id);
    if (order == orders_.end()) {
        throw std::invalid_argument("unknown live order");
    }
    return order;
}

void OrderBook::add(std::uint64_t id, LiveOrder order) {
    if (order.shares_qty == 0 || (order.side != OrderSide::buy && order.side != OrderSide::sell)) {
        throw std::invalid_argument("invalid displayed order");
    }
    const auto [inserted_order, inserted] = orders_.emplace(id, order);
    if (!inserted) {
        throw std::invalid_argument("duplicate live order");
    }

    try {
        auto& side = levels(order.side);
        auto level = side.try_emplace(order.price_ticks, 0).first;
        if (std::numeric_limits<std::uint64_t>::max() - level->second < order.shares_qty) {
            throw std::overflow_error("price level share count overflow");
        }
        level->second += order.shares_qty;
    } catch (...) {
        orders_.erase(inserted_order);
        throw;
    }
}

void OrderBook::debit_level(const LiveOrder& order, std::uint32_t quantity) {
    auto& side = levels(order.side);
    const auto level = side.find(order.price_ticks);
    level->second -= quantity;
    if (level->second == 0) {
        side.erase(level);
    }
}

void OrderBook::reduce(std::uint64_t id, std::uint32_t quantity) {
    const auto order = require_order(id);
    if (quantity == 0 || quantity > order->second.shares_qty) {
        throw std::invalid_argument("invalid order reduction");
    }
    debit_level(order->second, quantity);
    order->second.shares_qty -= quantity;
    if (order->second.shares_qty == 0) {
        orders_.erase(order);
    }
}

void OrderBook::remove(Orders::iterator order) {
    debit_level(order->second, order->second.shares_qty);
    orders_.erase(order);
}

void OrderBook::replace(const ReplaceOrder& update) {
    const auto old = require_order(update.old_order_id)->second;
    if (old.price_ticks == update.limit_price_ticks && update.shares_qty != 0) {
        auto& quantity = levels(old.side).find(old.price_ticks)->second;
        const auto remaining = quantity - old.shares_qty;
        if (std::numeric_limits<std::uint64_t>::max() - remaining < update.shares_qty) {
            throw std::overflow_error("price level share count overflow");
        }
        if (!orders_.emplace(update.new_order_id,
                             LiveOrder{old.side, old.price_ticks, update.shares_qty}).second) {
            throw std::invalid_argument("duplicate live order");
        }
        quantity = remaining + update.shares_qty;
        orders_.erase(update.old_order_id);
        return;
    }

    add(update.new_order_id, {old.side, update.limit_price_ticks, update.shares_qty});
    // Insertion may rehash the order map. Look up the old ID again.
    remove(require_order(update.old_order_id));
}

} // namespace ticktangle
