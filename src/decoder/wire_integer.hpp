#pragma once

#include <cstddef>
#include <span>

namespace ticktangle::decoder {

template <typename Integer>
Integer read_big_endian(std::span<const std::byte> bytes) {
    Integer value = 0;
    for (const auto byte : bytes) {
        value = static_cast<Integer>((value << 8) | std::to_integer<unsigned>(byte));
    }
    return value;
}

} // namespace ticktangle::decoder
