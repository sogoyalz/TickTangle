#include "ticktangle/archive_quote_lifetimes.hpp"
#include <iostream>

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

InstrumentState &
require_instrument(std::map<std::uint16_t, InstrumentState> &instruments,
                   std::uint16_t locate) {
  const auto entry = instruments.find(locate);
  if (entry == instruments.end()) {
    throw std::runtime_error("quote boundary has no session directory entry");
  }
  return entry->second;
}

void update_eligibility(InstrumentState &state, QuoteStamp stamp,
                        const SessionRegistry &registry) {
  const auto *instrument = registry.resolve(state.result.stock_locate);
  const bool trading = registry.phase() == SessionPhase::market_hours &&
                       instrument &&
                       instrument->trading_state == TradingState::trading &&
                       !state.operational_halt;
  state.result.lifetimes.set_trading(stamp, trading);
}

} // namespace

ArchiveQuoteLifetimes
derive_archive_quote_lifetimes(std::istream &archive,
                               const ArchiveQuoteSink *sink) {
  std::map<std::uint16_t, InstrumentState> instruments;
  std::optional<std::uint64_t> previous_ns;
  std::vector<ReplayJob> jobs;
  auto inventory = read_session_archive(
      archive,
      [&](std::uint64_t ordinal, const ItchHeader &header, auto body,
          const SessionRegistry &registry,
          const std::optional<OrderDelta> &delta) {
        if (previous_ns && header.timestamp_ns < *previous_ns) {
          throw std::runtime_error("archive timestamp inversion");
        }
        previous_ns = header.timestamp_ns;
        const QuoteStamp stamp{header.timestamp_ns, ordinal};
        if (header.message_type == 'S' &&
            (body[11] == std::byte{'Q'} || body[11] == std::byte{'M'})) {
          std::cerr << "signal " << char(body[11]) << " " << ordinal << " "
                    << header.timestamp_ns << "\n";
          if ((body[11] == std::byte{'Q'} &&
               (header.timestamp_ns < 34200000000000ULL ||
                header.timestamp_ns >= 57600000000000ULL)) ||
              (body[11] == std::byte{'M'} &&
               header.timestamp_ns <= 34200000000000ULL))
            throw std::runtime_error("unsupported signal window");
        }
        const auto locate = header.stock_locate;
        if (delta) {
          auto &state = require_instrument(instruments, locate);
          state.book.apply(*delta);
          const ReplayJob job{ordinal, header.timestamp_ns, locate,
                              header.message_type};
          if (sink) {
            state.result.lifetimes.observe(stamp, state.book, sink->job(job));
          } else {
            state.result.lifetimes.observe(stamp, state.book);
            jobs.push_back(job);
          }
          return;
        }

        switch (header.message_type) {
        case 'R': {
          if (instruments.contains(locate))
            break;
          const auto &symbol = registry.resolve(locate)->padded_symbol;
          QuoteLifetimes lifetimes;
          if (sink) {
            sink->instrument(locate, symbol);
            lifetimes =
                QuoteLifetimes([sink, locate](const QuoteVersion &version,
                                              QuoteTiming timing) {
                  sink->version(locate, version, timing);
                });
          }
          instruments.emplace(
              locate, InstrumentState{OrderBook{locate},
                                      {locate, symbol, std::move(lifetimes)},
                                      false});
          break;
        }
        case 'H':
          update_eligibility(require_instrument(instruments, locate), stamp,
                             registry);
          break;
        case 'S':
          if (body[11] == std::byte{'Q'} || body[11] == std::byte{'M'} ||
              body[11] == std::byte{'E'}) {
            for (auto &entry : instruments) {
              update_eligibility(entry.second, stamp, registry);
            }
          }
          break;
        case 'Q':
        case 'h': {
          auto &state = require_instrument(instruments, locate);
          const bool cross = header.message_type == 'Q';
          const auto offset = cross ? 19u : 11u;
          for (std::size_t index = 0; index < 8; ++index) {
            if (std::to_integer<char>(body[offset + index]) !=
                state.result.padded_symbol[index]) {
              throw std::runtime_error(
                  "boundary stock disagrees with session directory");
            }
          }
          if (cross) {
            state.result.lifetimes.auction_boundary(stamp);
            break;
          }
          const auto center = body[19];
          if (center != std::byte{'Q'} && center != std::byte{'B'} &&
              center != std::byte{'X'}) {
            throw std::runtime_error("unknown operational halt market center");
          }
          if (body[20] != std::byte{'H'} && body[20] != std::byte{'T'}) {
            throw std::runtime_error("invalid operational halt action");
          }
          if (center == std::byte{'Q'}) {
            state.operational_halt = body[20] == std::byte{'H'};
            update_eligibility(state, stamp, registry);
          }
          break;
        }
        default:
          break;
        }
      },
      MarketHoursRequirement::required);

  ArchiveQuoteLifetimes result{inventory, {}, std::move(jobs)};
  result.instruments.reserve(instruments.size());
  for (auto &entry : instruments) {
    auto &instrument = entry.second.result;
    instrument.lifetimes.finish();
    result.instruments.push_back(std::move(instrument));
  }
  return result;
}

} // namespace ticktangle
