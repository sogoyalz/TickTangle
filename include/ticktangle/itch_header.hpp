#pragma once

#include <cstddef>
#include <cstdint>
#include <span>

namespace ticktangle {

inline constexpr std::size_t itch_header_bytes = 11;

struct ItchHeader {
    std::uint8_t message_type;
    std::uint16_t stock_locate;
    std::uint16_t tracking_number;
    std::uint64_t timestamp_ns;
};

// Reads the common header from a framed body. Message-specific validation
// belongs to the caller. Throws on a short header or out-of-day timestamp.
[[nodiscard]] ItchHeader decode_itch_header(std::span<const std::byte> body);

} // namespace ticktangle
