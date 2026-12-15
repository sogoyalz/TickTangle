#pragma once

#include <algorithm>
#include <cstdint>
#include <limits>
#include <stdexcept>

namespace ticktangle {

inline std::uint64_t checked_fifo_finish(std::uint64_t start_ns, std::uint64_t cost_ns) {
    if (cost_ns > std::numeric_limits<std::uint64_t>::max() - start_ns) {
        throw std::overflow_error("FIFO completion exceeds the replay clock");
    }
    return start_ns + cost_ns;
}

} // namespace ticktangle
