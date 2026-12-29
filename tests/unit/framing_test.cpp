#include "ticktangle/framing.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <stdexcept>
#include <vector>

using ticktangle::FrameReader;

int main() {
    std::array<std::byte, 14> frame{std::byte{0}, std::byte{12}, std::byte{0x53}};
    frame.back() = std::byte{0x4f};
    const std::span<const std::byte> bytes{frame};
    const auto body = bytes.subspan(2);
    std::vector<std::byte> stream(bytes.begin(), bytes.end());
    stream.insert(stream.end(), bytes.begin(), bytes.end());
    const std::span<const std::byte> input{stream};

    for (std::size_t split = 0; split <= input.size(); ++split) {
        FrameReader reader;
        int emitted = 0;
        const auto sink = [&](auto actual) {
            if (!std::ranges::equal(actual, body)) {
                throw std::logic_error("frame body mismatch");
            }
            ++emitted;
        };
        reader.consume(input.first(split), sink);
        reader.consume(input.subspan(split), sink);
        reader.finish();
        if (emitted != 2) {
            std::cerr << "wrong frame count at split " << split << '\n';
            return 1;
        }
    }

    for (std::size_t length = 1; length < frame.size(); ++length) {
        FrameReader reader;
        reader.consume(bytes.first(length), [](auto) {
            throw std::logic_error("partial input emitted a frame");
        });
        try {
            reader.finish();
        } catch (const std::runtime_error&) {
            continue;
        }
        std::cerr << "accepted truncated frame of " << length << " bytes\n";
        return 1;
    }

    for (const auto length : {1u, 10u, 256u, 65535u}) {
        FrameReader reader;
        const std::array header{std::byte(length >> 8), std::byte(length & 0xff)};
        try {
            reader.consume(header, [](auto) {
                throw std::logic_error("invalid length emitted a frame");
            });
        } catch (const std::runtime_error&) {
            continue;
        }
        std::cerr << "accepted invalid body length " << length << '\n';
        return 1;
    }

    // BinaryFILE ends a complete session with a zero-length message.
    stream.insert(stream.end(), 2, std::byte{0});
    const std::span<const std::byte> ended{stream};
    for (std::size_t split = 0; split <= ended.size(); ++split) {
        FrameReader reader;
        int emitted = 0;
        const auto sink = [&](auto) { ++emitted; };
        reader.consume(ended.first(split), sink);
        reader.consume(ended.subspan(split), sink);
        reader.finish();
        if (emitted != 2) {
            std::cerr << "end marker changed the frame count at split " << split << '\n';
            return 1;
        }
        try {
            reader.consume(bytes.first(1), sink);
        } catch (const std::runtime_error&) {
            continue;
        }
        std::cerr << "accepted bytes after the end marker\n";
        return 1;
    }
}
