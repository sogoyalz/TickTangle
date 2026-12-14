#include "ticktangle/framing.hpp"
#include "ticktangle/itch_header.hpp"

#include <array>
#include <iostream>
#include <stdexcept>

namespace {

using ticktangle::decode_itch_header;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::logic_error(message);
    }
}

void require_rejected(std::span<const std::byte> body) {
    try {
        (void)decode_itch_header(body);
    } catch (const std::runtime_error&) {
        return;
    }
    throw std::logic_error("accepted an invalid common header");
}

void verify_headers() {
    // Length, S, locate 0x2345, tracking 0x6789, six timestamp bytes, event O.
    const std::array<unsigned char, 14> frame{
        0x00, 0x0c, 0x53, 0x23, 0x45, 0x67, 0x89, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc, 0x4f,
    };
    const auto wire = std::as_bytes(std::span{frame});
    const auto verify = [](const auto& header) {
        require(header.message_type == 0x53, "wrong message type");
        require(header.stock_locate == 9029, "wrong stock locate");
        require(header.tracking_number == 26505, "wrong tracking number");
        require(header.timestamp_ns == 20'015'998'343'868ULL, "wrong six-byte timestamp");
    };
    const auto body = wire.subspan(2);
    verify(decode_itch_header(body.first(ticktangle::itch_header_bytes)));

    ticktangle::FrameReader reader;
    int emitted = 0;
    for (std::size_t index = 0; index < wire.size(); ++index) {
        reader.consume(wire.subspan(index, 1), [&](auto framed_body) {
            verify(decode_itch_header(framed_body));
            ++emitted;
        });
    }
    reader.finish();
    require(emitted == 1, "expected exactly one frame");

    for (std::size_t size = 0; size < ticktangle::itch_header_bytes; ++size) {
        require_rejected(body.first(size));
    }

    const std::array<unsigned char, 11> midnight{0xff};
    const auto zero = decode_itch_header(std::as_bytes(std::span{midnight}));
    require(zero.message_type == 0xff, "raw message type was not preserved");
    require(zero.timestamp_ns == 0, "midnight timestamp should be valid");

    const std::array<unsigned char, 11> last_ns{
        0x53, 0xff, 0xff, 0x80, 0x01, 0x4e, 0x94, 0x91, 0x4e, 0xff, 0xff,
    };
    const auto last = decode_itch_header(std::as_bytes(std::span{last_ns}));
    require(last.stock_locate == 65535 && last.tracking_number == 32769,
            "unsigned header fields were not preserved");
    require(last.timestamp_ns == 86'399'999'999'999ULL, "wrong final nanosecond");

    const std::array<unsigned char, 11> next_day{
        0x53, 0, 0, 0, 0, 0x4e, 0x94, 0x91, 0x4f, 0, 0,
    };
    require_rejected(std::as_bytes(std::span{next_day}));
}

} // namespace

int main() {
    try {
        verify_headers();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
