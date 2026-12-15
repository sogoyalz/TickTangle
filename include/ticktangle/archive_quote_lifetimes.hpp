#pragma once

#include "ticktangle/quote_lifetimes.hpp"
#include "ticktangle/replay_job.hpp"
#include "ticktangle/session_inventory.hpp"

namespace ticktangle {

struct InstrumentQuoteLifetimes {
    std::uint16_t stock_locate;
    std::string padded_symbol;
    QuoteLifetimes lifetimes;
};

struct ArchiveQuoteLifetimes {
    SessionInventory inventory;
    std::vector<InstrumentQuoteLifetimes> instruments;
    std::vector<ReplayJob> jobs;
};

// Read one complete session in source order. Uses exchange timestamps as the
// effective clock and rejects inversions. Regular hours, stock trading state,
// Nasdaq operational halts, and cross prints determine episode boundaries.
// Requires both regular-hours boundaries. Returns instruments in locate order
// only after all frames and the gzip trailer have been validated.
[[nodiscard]] ArchiveQuoteLifetimes derive_archive_quote_lifetimes(std::istream& archive);

} // namespace ticktangle
