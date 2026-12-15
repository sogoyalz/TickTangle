#include "ticktangle/quote_lifetimes.hpp"

#include <stdexcept>
#include <utility>

namespace ticktangle {

QuoteLifetimes::QuoteLifetimes(QuoteVersionSink sink) : sink_(std::move(sink)) {}

void QuoteLifetimes::emit(QuoteVersion version) {
    if (sink_) {
        sink_(version, pending_->timing);
    } else {
        versions_.push_back(version);
    }
}

std::optional<std::uint64_t> QuoteVersion::lifetime_ns() const noexcept {
    if (!successor) {
        return std::nullopt;
    }
    return successor->time_ns - barrier.time_ns;
}

void QuoteLifetimes::advance(QuoteStamp stamp) {
    if (finished_) {
        throw std::logic_error("quote lifetime session is finished");
    }
    if (last_ && (stamp.time_ns < last_->time_ns || stamp.ordinal <= last_->ordinal)) {
        throw std::invalid_argument("quote observation is out of order");
    }
    if (last_ && stamp.time_ns != last_->time_ns) {
        flush_group();
    }
    last_ = stamp;
}

void QuoteLifetimes::flush_group() {
    if (!group_) {
        return;
    }
    if (previous_ && *previous_ != group_->prices) {
        if (pending_) {
            emit({pending_->prices, pending_->stamp, group_->stamp, std::nullopt});
        }
        pending_ = group_;
    }
    previous_ = group_->prices;
    group_.reset();
}

void QuoteLifetimes::end_episode(QuoteBoundary boundary) {
    if (pending_) {
        emit({pending_->prices, pending_->stamp, std::nullopt, boundary});
    }
    ++exclusions_[static_cast<std::size_t>(boundary)];
    previous_.reset();
    group_.reset();
    pending_.reset();
}

void QuoteLifetimes::set_trading(QuoteStamp stamp, bool trading) {
    advance(stamp);
    if (trading_ && !trading) {
        end_episode(QuoteBoundary::nontrading);
    }
    trading_ = trading;
}

void QuoteLifetimes::auction_boundary(QuoteStamp stamp) {
    exclude(stamp, QuoteBoundary::auction);
}

void QuoteLifetimes::exclude(QuoteStamp stamp, QuoteBoundary boundary) {
    if (static_cast<std::size_t>(boundary) >= exclusions_.size()) {
        throw std::invalid_argument("invalid quote boundary");
    }
    advance(stamp);
    end_episode(boundary);
}

void QuoteLifetimes::observe(QuoteStamp stamp, const OrderBook& book, QuoteTiming timing) {
    advance(stamp);
    if (!trading_) {
        ++exclusions_[static_cast<std::size_t>(QuoteBoundary::nontrading)];
        return;
    }

    if (book.bids().empty() || book.asks().empty()) {
        end_episode(QuoteBoundary::missing_side);
        return;
    }
    const QuotePrices prices{book.bids().rbegin()->first, book.asks().begin()->first};
    if (prices.bid_ticks == 0 || prices.ask_ticks == 0) {
        end_episode(QuoteBoundary::zero_price);
        return;
    }
    if (prices.bid_ticks >= prices.ask_ticks) {
        end_episode(QuoteBoundary::locked_or_crossed);
        return;
    }
    group_ = Snapshot{prices, stamp, timing};
}

void QuoteLifetimes::finish() {
    if (!finished_) {
        flush_group();
        end_episode(QuoteBoundary::session_end);
        sink_ = {};
        finished_ = true;
    }
}

std::uint64_t QuoteLifetimes::exclusions(QuoteBoundary boundary) const {
    return exclusions_.at(static_cast<std::size_t>(boundary));
}

} // namespace ticktangle
