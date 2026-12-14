#pragma once

#include "ticktangle/itch_header.hpp"

#include <array>
#include <optional>
#include <variant>

namespace ticktangle {

enum class OrderSide { buy, sell };

struct AddOrder {
    std::uint64_t order_id;
    OrderSide side;
    std::uint32_t shares_qty;
    std::array<char, 8> padded_stock;
    std::uint32_t limit_price_ticks;
    std::optional<std::array<char, 4>> attribution;
};

struct ExecutionDetails {
    bool printable;
    std::uint32_t execution_price_ticks;
};

struct ExecuteOrder {
    std::uint64_t order_id;
    std::uint32_t executed_qty;
    std::uint64_t match_id;
    std::optional<ExecutionDetails> details;
};

struct CancelOrder {
    std::uint64_t order_id;
    std::uint32_t canceled_qty;
};

struct DeleteOrder {
    std::uint64_t order_id;
};

struct ReplaceOrder {
    std::uint64_t old_order_id;
    std::uint64_t new_order_id;
    std::uint32_t shares_qty;
    std::uint32_t limit_price_ticks;
};

struct OrderDelta {
    ItchHeader header;
    std::variant<AddOrder, ExecuteOrder, CancelOrder, DeleteOrder, ReplaceOrder> update;
};

// Decode one framed A/F/E/C/X/D/U body. Price ticks are 1/10,000 dollar.
// Throws on unsupported types, invalid lengths, or invalid wire flags.
// Directory matching and live order invariants are checked downstream.
[[nodiscard]] OrderDelta decode_order_delta(std::span<const std::byte> body);

} // namespace ticktangle
