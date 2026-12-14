#pragma once

#include "ticktangle/order_book.hpp"

#include <array>
#include <optional>
#include <vector>

namespace ticktangle {

struct QuoteStamp {
    std::uint64_t time_ns;
    std::uint64_t ordinal;
};

struct QuotePrices {
    std::uint32_t bid_ticks;
    std::uint32_t ask_ticks;

    bool operator==(const QuotePrices&) const = default;
};

enum class QuoteBoundary { nontrading, auction, missing_side, zero_price, locked_or_crossed, session_end, count };

struct QuoteVersion {
    QuotePrices prices;
    QuoteStamp barrier;
    std::optional<QuoteStamp> successor;
    std::optional<QuoteBoundary> censor;

    [[nodiscard]] std::optional<std::uint64_t> lifetime_ns() const noexcept;
};

// One instrument and one session. Feed post-update book snapshots and controls
// in wire order using a nondecreasing effective clock. Book updates still apply
// outside trading; only lifetime observations are masked.
class QuoteLifetimes {
public:
    // True only during regular hours with the instrument in trading state.
    // Repeated status values preserve the current episode.
    void set_trading(QuoteStamp stamp, bool trading);
    void auction_boundary(QuoteStamp stamp);
    void observe(QuoteStamp stamp, const OrderBook& book);
    void finish();

    [[nodiscard]] const std::vector<QuoteVersion>& versions() const noexcept { return versions_; }
    // Counts boundary or masked observations, including those with no open version.
    [[nodiscard]] std::uint64_t exclusions(QuoteBoundary boundary) const;

private:
    struct Snapshot {
        QuotePrices prices;
        QuoteStamp stamp;
    };

    void advance(QuoteStamp stamp);
    void flush_group();
    void end_episode(QuoteBoundary boundary);

    bool trading_ = false;
    bool finished_ = false;
    std::optional<QuoteStamp> last_;
    std::optional<QuotePrices> previous_;
    std::optional<Snapshot> group_;
    std::optional<Snapshot> pending_;
    std::vector<QuoteVersion> versions_;
    std::array<std::uint64_t, static_cast<std::size_t>(QuoteBoundary::count)> exclusions_{};
};

} // namespace ticktangle
