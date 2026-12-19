#include "ticktangle/quote_lifetimes.hpp"

#include <iostream>
#include <stdexcept>

namespace {

using namespace ticktangle;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::logic_error(message);
    }
}

struct Trace {
    OrderBook book{1};
    QuoteLifetimes quotes;
    std::uint64_t ordinal = 0;

    QuoteStamp stamp(std::uint64_t time) { return {time, ++ordinal}; }

    template <typename Update>
    std::uint64_t apply(std::uint64_t time, Update update) {
        const auto arrival = stamp(time);
        book.apply({{0, 1, 0, time}, update});
        quotes.observe(arrival, book);
        return arrival.ordinal;
    }

    std::uint64_t add(std::uint64_t time, std::uint64_t id, OrderSide side, std::uint32_t price) {
        return apply(time, AddOrder{id, side, 10, {}, price, std::nullopt});
    }

    void baseline() {
        quotes.set_trading(stamp(0), true);
        add(1, 1, OrderSide::buy, 100);
        add(1, 2, OrderSide::sell, 110);
    }
};

void verify_size_only_label() {
    Trace trace;
    trace.baseline();
    const auto label = [&] {
        return std::pair{*trace.book.bids().rbegin(), *trace.book.asks().begin()};
    };
    const auto initial = label();
    trace.apply(2, CancelOrder{1, 3});
    const auto reduced = label();
    trace.add(3, 3, OrderSide::sell, 110);
    const auto increased = label();
    trace.quotes.finish();
    require(trace.quotes.versions().empty() && initial != reduced && reduced != increased &&
            reduced.first.second == 7 && increased.second.second == 20,
            "size labels must change without producing price versions");
}

void verify_ties_and_size() {
    Trace trace;
    trace.baseline();
    trace.add(2, 3, OrderSide::buy, 101);
    trace.add(2, 4, OrderSide::buy, 102);
    const auto barrier = trace.add(2, 5, OrderSide::buy, 90); // Depth-only job.
    trace.add(3, 6, OrderSide::buy, 103);
    trace.apply(3, DeleteOrder{6}); // Reverts within the same group.
    trace.apply(4, CancelOrder{4, 2}); // Size-only update.
    const auto successor = trace.add(5, 7, OrderSide::buy, 104);
    trace.quotes.finish();

    const auto& versions = trace.quotes.versions();
    require(versions.size() == 2, "tie or size-only update created an extra version");
    require(versions[0].prices == QuotePrices{102, 110} &&
                versions[0].barrier.ordinal == barrier &&
                versions[0].successor && versions[0].successor->ordinal == successor &&
                versions[0].lifetime_ns() == 3 && !versions[0].censor,
            "tied barrier or successor mismatch");
    require(!versions[1].lifetime_ns() && versions[1].censor == QuoteBoundary::session_end,
            "final version acquired an invented deadline");
}

void verify_halt_and_resume() {
    Trace trace;
    trace.baseline();
    trace.add(2, 3, OrderSide::buy, 101);
    trace.add(4, 4, OrderSide::buy, 102);
    trace.quotes.set_trading(trace.stamp(4), false); // Discards the unsettled tied group.
    trace.add(5, 5, OrderSide::buy, 103); // Maintain the book during the halt.
    trace.quotes.set_trading(trace.stamp(9), true);
    trace.add(10, 6, OrderSide::buy, 104); // Establishes the new baseline.
    const auto barrier = trace.add(11, 7, OrderSide::buy, 105);
    trace.quotes.set_trading(trace.stamp(12), true); // Repeated status is not a boundary.
    trace.add(13, 8, OrderSide::buy, 106);
    trace.quotes.finish();

    const auto& versions = trace.quotes.versions();
    require(trace.book.orders().contains(5), "halt stopped book maintenance");
    require(versions.size() == 3, "unexpected version count around halt");
    require(versions[0].barrier.time_ns == 2 && !versions[0].successor &&
                versions[0].censor == QuoteBoundary::nontrading,
            "halt did not censor the pending version");
    require(versions[1].barrier.ordinal == barrier && versions[1].lifetime_ns() == 2,
            "resume did not establish a fresh baseline");
    require(trace.quotes.exclusions(QuoteBoundary::nontrading) == 2,
            "expected one halt and one masked update");
}

void verify_episode_boundaries() {
    Trace trace;
    trace.baseline();
    trace.add(2, 3, OrderSide::buy, 101);
    trace.apply(3, DeleteOrder{2});
    trace.add(4, 4, OrderSide::sell, 111);
    trace.add(5, 5, OrderSide::buy, 102);
    trace.add(6, 6, OrderSide::buy, 111); // Locked.
    trace.apply(7, DeleteOrder{6});
    trace.add(8, 7, OrderSide::buy, 103);
    trace.quotes.auction_boundary(trace.stamp(9));
    trace.add(10, 8, OrderSide::buy, 104);
    trace.add(11, 9, OrderSide::buy, 105);
    trace.quotes.finish();
    trace.quotes.finish();

    const auto& versions = trace.quotes.versions();
    const std::array reasons{QuoteBoundary::missing_side, QuoteBoundary::locked_or_crossed,
                             QuoteBoundary::auction, QuoteBoundary::session_end};
    require(versions.size() == reasons.size(), "invalid episode transitions changed denominator");
    for (std::size_t index = 0; index < reasons.size(); ++index) {
        require(!versions[index].successor && versions[index].censor == reasons[index],
                "boundary did not censor for the expected reason");
    }
    require(trace.quotes.exclusions(QuoteBoundary::missing_side) == 2 &&
                trace.quotes.exclusions(QuoteBoundary::locked_or_crossed) == 1 &&
                trace.quotes.exclusions(QuoteBoundary::auction) == 1 &&
                trace.quotes.exclusions(QuoteBoundary::session_end) == 1,
            "unexpected exclusion counts including one-sided initialization");
}

void verify_order_rejection() {
    Trace trace;
    trace.baseline();
    try {
        trace.quotes.observe({0, trace.ordinal + 1}, trace.book);
        throw std::logic_error("accepted backwards effective time");
    } catch (const std::invalid_argument&) {
    }
    try {
        trace.quotes.observe({1, trace.ordinal}, trace.book);
        throw std::logic_error("accepted duplicate source ordinal");
    } catch (const std::invalid_argument&) {
    }
    trace.quotes.finish();
    require(trace.quotes.versions().empty(), "rejected observation corrupted the baseline");
}

} // namespace

int main() {
    try {
        verify_size_only_label();
        verify_ties_and_size();
        verify_halt_and_resume();
        verify_episode_boundaries();
        verify_order_rejection();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
