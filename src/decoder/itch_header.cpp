#include "ticktangle/itch_header.hpp"

#include "wire_integer.hpp"

#include <stdexcept>

namespace ticktangle {
ItchHeader decode_itch_header(std::span<const std::byte> body) {
    if (body.size() < itch_header_bytes) {
        throw std::runtime_error("incomplete ITCH common header");
    }

    const auto timestamp_ns = decoder::read_big_endian<std::uint64_t>(body.subspan(5, 6));
    if (timestamp_ns >= 86'400'000'000'000ULL) {
        throw std::runtime_error("ITCH timestamp outside session date");
    }

    return {
        std::to_integer<std::uint8_t>(body[0]),
        decoder::read_big_endian<std::uint16_t>(body.subspan(1, 2)),
        decoder::read_big_endian<std::uint16_t>(body.subspan(3, 2)),
        timestamp_ns,
    };
}

} // namespace ticktangle
