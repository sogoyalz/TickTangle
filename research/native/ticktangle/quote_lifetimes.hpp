#pragma once

#include "ticktangle/order_book.hpp"

#include <array>
#include <functional>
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

enum class QuoteBoundary {
    nontrading, auction, missing_side, zero_price, locked_or_crossed, session_end, book_reset, count
};

inline constexpr std::array quote_boundary_names{
    "nontrading", "auction", "missing_side", "zero_price", "locked_or_crossed", "session_end", "book_reset"
};
static_assert(quote_boundary_names.size() == static_cast<std::size_t>(QuoteBoundary::count));

struct QuoteVersion {
    QuotePrices prices;
    QuoteStamp barrier;
    std::optional<QuoteStamp> successor;
    std::optional<QuoteBoundary> censor;

    [[nodiscard]] std::optional<std::uint64_t> lifetime_ns() const noexcept;
};

struct QuoteTiming {
#ifdef TT_CONTROLS
    std::array<std::uint64_t,27> finishes{};
#endif
#ifdef TT_GRID
    std::array<std::array<std::uint64_t,3>,11> clocks{};
#endif
    std::uint64_t cpu_finish_ns = 0;
    std::uint64_t job_index = 0;
    std::uint64_t finish_ns = 0;
    std::uint64_t isolated_finish_ns = 0;
};

using QuoteVersionSink = std::function<void(const QuoteVersion&, QuoteTiming)>;

// One instrument and one session. Feed post-update book snapshots and controls
// in wire order using a nondecreasing effective clock. Book updates still apply
// outside trading; only lifetime observations are masked.
class QuoteLifetimes {
public:
    // A sink receives finalized versions instead of collecting them in RAM.
    QuoteLifetimes() = default;
    explicit QuoteLifetimes(QuoteVersionSink sink);
    // True only during regular hours with the instrument in trading state.
    // Repeated status values preserve the current episode.
    void set_trading(QuoteStamp stamp, bool trading);
    void auction_boundary(QuoteStamp stamp);
    // End the current valid episode at a source boundary.
    void exclude(QuoteStamp stamp, QuoteBoundary boundary);
    void observe(QuoteStamp stamp, const OrderBook& book, QuoteTiming timing = {});
    void finish();

    [[nodiscard]] const std::vector<QuoteVersion>& versions() const noexcept { return versions_; }
    // Counts boundary or masked observations, including those with no open version.
    [[nodiscard]] std::uint64_t exclusions(QuoteBoundary boundary) const;

private:
    struct Snapshot {
        QuotePrices prices;
        QuoteStamp stamp;
        QuoteTiming timing;
    };

    void advance(QuoteStamp stamp);
    void flush_group();
    void end_episode(QuoteBoundary boundary);
    void emit(QuoteVersion version);

    bool trading_ = false;
    bool finished_ = false;
    std::optional<QuoteStamp> last_;
    std::optional<QuotePrices> previous_;
    std::optional<Snapshot> group_;
    std::optional<Snapshot> pending_;
    std::vector<QuoteVersion> versions_;
    QuoteVersionSink sink_;
    std::array<std::uint64_t, static_cast<std::size_t>(QuoteBoundary::count)> exclusions_{};
};

} // namespace ticktangle
