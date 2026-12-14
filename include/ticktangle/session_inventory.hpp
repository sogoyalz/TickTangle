#pragma once

#include <array>
#include <cstdint>
#include <iosfwd>

namespace ticktangle {

struct SessionInventory {
    std::array<std::uint64_t, 256> messages_by_type{};
    std::uint64_t total_messages = 0;
    std::uint64_t registered_instruments = 0;
    std::uint64_t displayed_deltas = 0;
};

// Return a receipt only for a valid single-member archive containing one
// session bounded by Start and End of Messages. Intermediate phases may
// be skipped, but must advance in order when present.
[[nodiscard]] SessionInventory reconcile_session_inventory(std::istream& archive);

} // namespace ticktangle
