#pragma once

#include "ticktangle/gzip_archive.hpp"
#include "ticktangle/order_delta.hpp"
#include "ticktangle/session_registry.hpp"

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

// Called after per-record validation and registry updates. The decoded delta
// is present only for displayed updates. Sink results remain provisional until
// gzip integrity and the session close have been verified.
using SessionSink = std::function<void(
    std::uint64_t ordinal, const ItchHeader&, std::span<const std::byte>,
    const SessionRegistry&, const std::optional<OrderDelta>&)>;

enum class MarketHoursRequirement { optional, required };

// Replay consumers can require both Start and End of Market Hours while
// structural inventory readers can still inspect sessions with skipped phases.
[[nodiscard]] SessionInventory read_session_archive(
    std::istream& archive, const SessionSink& sink,
    MarketHoursRequirement market_hours = MarketHoursRequirement::optional);

} // namespace ticktangle
