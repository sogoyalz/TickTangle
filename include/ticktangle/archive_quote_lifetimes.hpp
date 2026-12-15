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

struct ArchiveQuoteSink {
    std::function<void(std::uint16_t, const std::string&)> instrument;
    std::function<QuoteTiming(const ReplayJob&)> job;
    std::function<void(std::uint16_t, const QuoteVersion&, QuoteTiming)> version;
};

// Read one complete session in source order. Uses exchange timestamps as the
// effective clock and rejects inversions. Regular hours, stock trading state,
// Nasdaq operational halts, and cross prints determine episode boundaries.
// Requires both regular-hours boundaries. Returns instruments in locate order
// only after all frames and the gzip trailer have been validated.
// With a sink, jobs and versions are delivered provisionally and the result
// retains only the inventory, instrument directory, and exclusion counters.
[[nodiscard]] ArchiveQuoteLifetimes derive_archive_quote_lifetimes(
    std::istream& archive, const ArchiveQuoteSink* sink = nullptr);

} // namespace ticktangle
