#pragma once

#include "ticktangle/itch_header.hpp"

namespace ticktangle {

enum class MessageKind { session_control, order_delta, administrative, trade, imbalance };

struct MessageLayout {
    MessageKind kind;
    std::size_t body_bytes;
};

// ITCH 5.0 message inventory. Throws on unknown types.
[[nodiscard]] MessageLayout itch_message_layout(std::uint8_t type);

} // namespace ticktangle
