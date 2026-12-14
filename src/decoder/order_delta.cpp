#include "ticktangle/order_delta.hpp"

#include "ticktangle/itch_message.hpp"
#include "wire_integer.hpp"

#include <algorithm>
#include <stdexcept>

namespace ticktangle {
namespace {

using decoder::read_big_endian;

template <std::size_t size>
std::array<char, size> read_text(std::span<const std::byte, size> bytes) {
    std::array<char, size> field{};
    std::transform(bytes.begin(), bytes.end(), field.begin(), [](std::byte byte) {
        return std::to_integer<char>(byte);
    });
    return field;
}

OrderSide decode_side(std::byte side) {
    switch (std::to_integer<char>(side)) {
    case 'B': return OrderSide::buy;
    case 'S': return OrderSide::sell;
    default: throw std::runtime_error("invalid ITCH order side");
    }
}

bool decode_printable(std::byte printable) {
    switch (std::to_integer<char>(printable)) {
    case 'Y': return true;
    case 'N': return false;
    default: throw std::runtime_error("invalid ITCH execution printability");
    }
}

} // namespace

OrderDelta decode_order_delta(std::span<const std::byte> body) {
    const auto header = decode_itch_header(body);
    const auto layout = itch_message_layout(header.message_type);
    if (layout.kind != MessageKind::order_delta || body.size() != layout.body_bytes) {
        throw std::runtime_error("invalid ITCH order message type or length");
    }

    const auto order_id = [&] { return read_big_endian<std::uint64_t>(body.subspan(11, 8)); };

    switch (header.message_type) {
    case 'A':
    case 'F': {
        const bool attributed = header.message_type == 'F';
        AddOrder add{
            order_id(),
            decode_side(body[19]),
            read_big_endian<std::uint32_t>(body.subspan(20, 4)),
            read_text(body.subspan<24, 8>()),
            read_big_endian<std::uint32_t>(body.subspan(32, 4)),
            std::nullopt,
        };
        if (attributed) {
            add.attribution = read_text(body.subspan<36, 4>());
        }
        return {header, add};
    }
    case 'E':
    case 'C': {
        const bool priced = header.message_type == 'C';
        ExecuteOrder execution{
            order_id(),
            read_big_endian<std::uint32_t>(body.subspan(19, 4)),
            read_big_endian<std::uint64_t>(body.subspan(23, 8)),
            std::nullopt,
        };
        if (priced) {
            execution.details = ExecutionDetails{
                decode_printable(body[31]),
                read_big_endian<std::uint32_t>(body.subspan(32, 4)),
            };
        }
        return {header, execution};
    }
    case 'X':
        return {header, CancelOrder{
            order_id(),
            read_big_endian<std::uint32_t>(body.subspan(19, 4)),
        }};
    case 'D':
        return {header, DeleteOrder{order_id()}};
    case 'U':
        return {header, ReplaceOrder{
            order_id(),
            read_big_endian<std::uint64_t>(body.subspan(19, 8)),
            read_big_endian<std::uint32_t>(body.subspan(27, 4)),
            read_big_endian<std::uint32_t>(body.subspan(31, 4)),
        }};
    default:
        throw std::runtime_error("unsupported ITCH order message type");
    }
}

} // namespace ticktangle
