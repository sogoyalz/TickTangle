#pragma once

#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <unordered_map>
#include <unordered_set>

namespace ticktangle {

enum class SessionPhase {
    awaiting_messages,
    receiving_messages,
    system_hours,
    market_hours,
    after_market_hours,
    after_system_hours,
    closed,
};

enum class TradingState { unknown, halted, paused, quotation_only, trading };

struct Instrument {
    std::size_t dense_key;
    std::string padded_symbol;
    TradingState trading_state;
};

class SessionRegistry {
public:
    // Consume a framed R, H, or S body. Invalid records throw without
    // changing the registry. Other message types belong to the caller.
    void apply(std::span<const std::byte> body);

    [[nodiscard]] SessionPhase phase() const noexcept { return phase_; }

    // Borrowed until the session closes or the registry is destroyed.
    [[nodiscard]] const Instrument* resolve(std::uint16_t stock_locate) const;

private:
    void apply_system_event(std::byte event);

    SessionPhase phase_ = SessionPhase::awaiting_messages;
    std::unordered_map<std::uint16_t, Instrument> instruments_;
    std::unordered_set<std::string> registered_symbols_;
};

} // namespace ticktangle
