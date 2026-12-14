#pragma once

#include <cstdint>

namespace ticktangle {

// Archive record IDs are global within the session. Control records leave
// gaps in the ordinal sequence and carry no modeled service cost.
struct ReplayJob {
    std::uint64_t ordinal;
    std::uint64_t arrival_ns;
    std::uint16_t stock_locate;
    std::uint8_t message_type;
};

} // namespace ticktangle
