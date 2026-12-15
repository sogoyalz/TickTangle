#include "ticktangle/archive_quote_lifetimes.hpp"

#include <map>
#include <stdexcept>
#include <utility>

namespace ticktangle {
namespace {

struct InstrumentState {
    OrderBook book;
    InstrumentQuoteLifetimes result;
    bool operational_halt = false;
};

InstrumentState& require_instrument(std::map<std::uint16_t, InstrumentState>& instruments,
                                    std::uint16_t locate) {
    const auto entry = instruments.find(locate);
    if (entry == instruments.end()) {
        throw std::runtime_error("quote boundary has no session directory entry");
    }
    return entry->second;
}

void update_eligibility(InstrumentState& state, QuoteStamp stamp, const SessionRegistry& registry) {
    const auto* instrument = registry.resolve(state.result.stock_locate);
    const bool trading = registry.phase() == SessionPhase::market_hours &&
                         instrument && instrument->trading_state == TradingState::trading &&
                         !state.operational_halt;
    state.result.lifetimes.set_trading(stamp, trading);
}

} // namespace

ArchiveQuoteLifetimes derive_archive_quote_lifetimes(std::istream& archive) {
    std::map<std::uint16_t, InstrumentState> instruments;
    std::optional<std::uint64_t> previous_ns;
    std::vector<ReplayJob> jobs;
    bool saw_market_open = false;
    bool saw_market_close = false;
    auto inventory = read_session_archive(archive, [&](std::uint64_t ordinal, const ItchHeader& header,
                                                       auto body, const SessionRegistry& registry,
                                                       const std::optional<OrderDelta>& delta) {
        if (previous_ns && header.timestamp_ns < *previous_ns) {
            throw std::runtime_error("archive timestamp inversion");
        }
        previous_ns = header.timestamp_ns;
        const QuoteStamp stamp{header.timestamp_ns, ordinal};
        const auto locate = header.stock_locate;
        if (delta) {
            auto& state = require_instrument(instruments, locate);
            state.book.apply(*delta);
            state.result.lifetimes.observe(stamp, state.book);
            jobs.push_back({ordinal, header.timestamp_ns, locate, header.message_type});
            return;
        }

        switch (header.message_type) {
        case 'R':
            instruments.emplace(locate, InstrumentState{
                OrderBook{locate}, {locate, registry.resolve(locate)->padded_symbol, {}}, false});
            break;
        case 'H':
            update_eligibility(require_instrument(instruments, locate), stamp, registry);
            break;
        case 'S':
            saw_market_open |= body[11] == std::byte{'Q'};
            saw_market_close |= body[11] == std::byte{'M'};
            if (body[11] == std::byte{'C'} && !saw_market_open) {
                throw std::runtime_error("incomplete scoring session: missing Start of Market Hours (S/Q)");
            }
            if (body[11] == std::byte{'C'} && !saw_market_close) {
                throw std::runtime_error("incomplete scoring session: missing End of Market Hours (S/M)");
            }
            if (body[11] == std::byte{'Q'} || body[11] == std::byte{'M'} ||
                body[11] == std::byte{'E'}) {
                for (auto& entry : instruments) {
                    update_eligibility(entry.second, stamp, registry);
                }
            }
            break;
        case 'Q':
            require_instrument(instruments, locate).result.lifetimes.auction_boundary(stamp);
            break;
        case 'h':
            if (body[19] == std::byte{'Q'}) { // Nasdaq market center.
                auto& state = require_instrument(instruments, locate);
                if (body[20] != std::byte{'H'} && body[20] != std::byte{'T'}) {
                    throw std::runtime_error("invalid Nasdaq operational halt action");
                }
                for (std::size_t index = 0; index < 8; ++index) {
                    if (std::to_integer<char>(body[11 + index]) != state.result.padded_symbol[index]) {
                        throw std::runtime_error("operational halt stock disagrees with session directory");
                    }
                }
                state.operational_halt = body[20] == std::byte{'H'};
                update_eligibility(state, stamp, registry);
            }
            break;
        default:
            break;
        }
    });

    ArchiveQuoteLifetimes result{inventory, {}, std::move(jobs)};
    result.instruments.reserve(instruments.size());
    for (auto& entry : instruments) {
        auto& instrument = entry.second.result;
        instrument.lifetimes.finish();
        result.instruments.push_back(std::move(instrument));
    }
    return result;
}

} // namespace ticktangle
