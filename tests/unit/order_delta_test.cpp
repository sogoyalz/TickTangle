#include "ticktangle/framing.hpp"
#include "ticktangle/order_delta.hpp"

#include <array>
#include <iostream>
#include <stdexcept>

namespace {

using namespace ticktangle;

// Literal ITCH bodies. The repeated header and order-reference bytes make
// field offsets visible. Wide fields use asymmetric bytes across both halves.
constexpr unsigned char add[]{
    'A', 0x23, 0x45, 0x67, 0x89, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc,
    0xf1, 0x23, 0x45, 0x67, 0x89, 0xab, 0xcd, 0xef,
    'B', 0x01, 0x02, 0x03, 0x04, 'A', 'A', 'P', 'L', ' ', ' ', ' ', ' ',
    0x00, 0x12, 0x34, 0x56,
};
constexpr unsigned char attributed_add[]{
    'F', 0x23, 0x45, 0x67, 0x89, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc,
    0xf1, 0x23, 0x45, 0x67, 0x89, 0xab, 0xcd, 0xef,
    'S', 0x80, 0x01, 0x02, 0x03, 'M', 'S', 'F', 'T', ' ', ' ', ' ', ' ',
    0x00, 0x65, 0x43, 0x21, 'A', 'B', 'C', ' ',
};
constexpr unsigned char execute[]{
    'E', 0x23, 0x45, 0x67, 0x89, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc,
    0xf1, 0x23, 0x45, 0x67, 0x89, 0xab, 0xcd, 0xef,
    0x00, 0x01, 0x02, 0x03, 0x87, 0x65, 0x43, 0x21, 0x0f, 0xed, 0xcb, 0xa9,
};
constexpr unsigned char priced_execute[]{
    'C', 0x23, 0x45, 0x67, 0x89, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc,
    0xf1, 0x23, 0x45, 0x67, 0x89, 0xab, 0xcd, 0xef,
    0x00, 0x03, 0x02, 0x01, 0x98, 0x76, 0x54, 0x32, 0x10, 0xfe, 0xdc, 0xba,
    'N', 0x00, 0x21, 0x43, 0x65,
};
constexpr unsigned char cancel[]{
    'X', 0x23, 0x45, 0x67, 0x89, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc,
    0xf1, 0x23, 0x45, 0x67, 0x89, 0xab, 0xcd, 0xef, 0x00, 0x04, 0x05, 0x06,
};
constexpr unsigned char remove[]{
    'D', 0x23, 0x45, 0x67, 0x89, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc,
    0xf1, 0x23, 0x45, 0x67, 0x89, 0xab, 0xcd, 0xef,
};
constexpr unsigned char replace[]{
    'U', 0x23, 0x45, 0x67, 0x89, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc,
    0xf1, 0x23, 0x45, 0x67, 0x89, 0xab, 0xcd, 0xef,
    0xa0, 0xb1, 0xc2, 0xd3, 0xe4, 0xf5, 0x06, 0x17,
    0x00, 0x07, 0x08, 0x09, 0x00, 0x98, 0x76, 0x54,
};

constexpr std::uint64_t order_id = 0xf123456789abcdefULL;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::logic_error(message);
    }
}

void require_rejected(std::span<const std::byte> bytes) {
    try {
        (void)decode_order_delta(bytes);
    } catch (const std::runtime_error&) {
        return;
    }
    throw std::logic_error("invalid order body accepted");
}

template <typename Update, std::size_t size>
Update check_fixture(const unsigned char (&fixture)[size], unsigned char type) {
    const auto bytes = std::as_bytes(std::span{fixture});
    FrameReader reader;
    const std::array length{std::byte{0}, std::byte{size}};
    std::optional<OrderDelta> decoded;
    const auto sink = [&](auto body) { decoded = decode_order_delta(body); };
    reader.consume(length, sink);
    reader.consume(bytes.first(13), sink);
    reader.consume(bytes.subspan(13), sink);
    reader.finish();

    require(decoded.has_value(), "frame did not reach the order decoder");
    const auto& header = decoded->header;
    require(header.message_type == type && header.stock_locate == 0x2345 &&
                header.tracking_number == 0x6789 && header.timestamp_ns == 20'015'998'343'868ULL,
            "common header mismatch");

    for (std::size_t length = 0; length < bytes.size(); ++length) {
        require_rejected(bytes.first(length));
    }
    std::array<std::byte, size + 1> oversized{};
    for (std::size_t i = 0; i < size; ++i) {
        oversized[i] = bytes[i];
    }
    require_rejected(oversized);
    return std::get<Update>(decoded->update);
}

void verify_deltas() {
    const auto a = check_fixture<AddOrder>(add, 'A');
    require(a.order_id == order_id && a.side == OrderSide::buy && a.shares_qty == 0x01020304 &&
                a.padded_stock == std::array{'A', 'A', 'P', 'L', ' ', ' ', ' ', ' '} &&
                a.limit_price_ticks == 0x00123456 && !a.attribution,
            "A fields mismatch");

    const auto f = check_fixture<AddOrder>(attributed_add, 'F');
    require(f.order_id == order_id && f.side == OrderSide::sell && f.shares_qty == 0x80010203 &&
                f.padded_stock == std::array{'M', 'S', 'F', 'T', ' ', ' ', ' ', ' '} &&
                f.limit_price_ticks == 0x00654321 &&
                f.attribution == std::array{'A', 'B', 'C', ' '},
            "F fields mismatch");

    const auto e = check_fixture<ExecuteOrder>(execute, 'E');
    require(e.order_id == order_id && e.executed_qty == 0x00010203 &&
                e.match_id == 0x876543210fedcba9ULL && !e.details,
            "E fields mismatch");

    const auto c = check_fixture<ExecuteOrder>(priced_execute, 'C');
    require(c.order_id == order_id && c.executed_qty == 0x00030201 &&
                c.match_id == 0x9876543210fedcbaULL && c.details &&
                !c.details->printable && c.details->execution_price_ticks == 0x00214365,
            "C fields mismatch");

    const auto x = check_fixture<CancelOrder>(cancel, 'X');
    require(x.order_id == order_id && x.canceled_qty == 0x00040506, "X fields mismatch");

    const auto d = check_fixture<DeleteOrder>(remove, 'D');
    require(d.order_id == order_id, "D fields mismatch");

    const auto u = check_fixture<ReplaceOrder>(replace, 'U');
    require(u.old_order_id == order_id && u.new_order_id == 0xa0b1c2d3e4f50617ULL &&
                u.shares_qty == 0x00070809 && u.limit_price_ticks == 0x00987654,
            "U fields mismatch");
}

void verify_flags_and_type() {
    auto body = std::to_array(priced_execute);
    body[31] = 'Y';
    const auto printable = decode_order_delta(std::as_bytes(std::span{body}));
    require(std::get<ExecuteOrder>(printable.update).details.value().printable,
            "C printable flag not set");

    body[31] = '?';
    require_rejected(std::as_bytes(std::span{body}));

    body = std::to_array(add);
    body[19] = '?';
    require_rejected(std::as_bytes(std::span{body}));

    body = std::to_array(add);
    body[0] = 'P';
    require_rejected(std::as_bytes(std::span{body}));
}

} // namespace

int main() {
    try {
        verify_deltas();
        verify_flags_and_type();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
