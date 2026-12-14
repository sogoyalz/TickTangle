#include "ticktangle/framing.hpp"
#include "ticktangle/session_registry.hpp"

#include <array>
#include <iostream>
#include <stdexcept>
#include <utility>

namespace {

using ticktangle::SessionPhase;
using ticktangle::SessionRegistry;
using ticktangle::TradingState;

// Literal bodies in wire order, including padding in the eight-byte stock field.
constexpr std::array<unsigned char, 12> open{
    'S', 0x00, 0x00, 0x01, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 'O',
};
constexpr std::array<unsigned char, 39> directory{
    'R', 0x23, 0x45, 0x01, 0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0x02,
    'A', 'A', 'P', 'L', ' ', ' ', ' ', ' ',
    'Q', 'N', 0x00, 0x00, 0x00, 0x64, 'N', 'C', ' ', ' ', 'P',
    'N', 'N', ' ', 0x00, 0x00, 0x00, 0x00, 'N', 0x00,
};
constexpr std::array<unsigned char, 25> halt{
    'H', 0x23, 0x45, 0x01, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x03,
    'A', 'A', 'P', 'L', ' ', ' ', ' ', ' ',
    'H', ' ', 'T', '1', ' ', ' ',
};

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::logic_error(message);
    }
}

void require_rejected(SessionRegistry& registry, std::span<const std::byte> body) {
    try {
        registry.apply(body);
    } catch (const std::runtime_error&) {
        return;
    }
    throw std::logic_error("accepted an invalid session record");
}

template <std::size_t size>
auto bytes(const std::array<unsigned char, size>& body) {
    return std::as_bytes(std::span{body});
}

void verify_session() {
    SessionRegistry registry;
    require(registry.phase() == SessionPhase::awaiting_messages, "initial phase");
    require_rejected(registry, bytes(directory));

    auto event = open;
    event.back() = 'C';
    require_rejected(registry, bytes(event));
    registry.apply(bytes(open));

    require(registry.phase() == SessionPhase::receiving_messages, "start of messages");
    require_rejected(registry, bytes(open));
    require_rejected(registry, bytes(halt));

    // Feed the absolute body length and directory body in separate chunks.
    ticktangle::FrameReader reader;
    const std::array<unsigned char, 2> directory_length{0x00, 0x27};
    const auto sink = [&](std::span<const std::byte> body) { registry.apply(body); };
    reader.consume(bytes(directory_length), sink);
    reader.consume(bytes(directory), sink);
    reader.finish();

    const auto* apple = registry.resolve(0x2345);
    require(apple && apple->dense_key == 0 && apple->padded_symbol == "AAPL    " &&
                apple->trading_state == TradingState::unknown,
            "directory did not initialize the first instrument");

    auto second = directory;
    second[2] = 0x46;
    require_rejected(registry, bytes(second)); // Same stock, different locate.
    require(registry.resolve(0x2346) == nullptr, "duplicate symbol added a locate");
    second[11] = 'X';
    registry.apply(bytes(second));
    const auto* other = registry.resolve(0x2346);
    require(other && other->dense_key == 1, "next instrument did not receive the next key");
    second[2] = 0x45;
    require_rejected(registry, bytes(second)); // Same locate, different stock.
    require_rejected(registry, bytes(directory));

    registry.apply(bytes(halt));
    require(apple->trading_state == TradingState::halted, "halt not applied");
    auto action = halt;
    action[2] = 0x46;
    require_rejected(registry, bytes(action)); // Stock disagrees with locate.
    require(other->trading_state == TradingState::unknown, "mismatch changed trading state");
    action = halt;
    action[19] = '?';
    require_rejected(registry, bytes(action));
    require(apple->trading_state == TradingState::halted, "invalid status changed trading state");
    for (const auto& [code, state] : {
             std::pair{'P', TradingState::paused},
             std::pair{'Q', TradingState::quotation_only},
             std::pair{'T', TradingState::trading},
         }) {
        action[19] = code;
        registry.apply(bytes(action));
        require(apple->trading_state == state, "wrong trading state");
    }
    require(other->trading_state == TradingState::unknown, "trading action leaked across stocks");

    for (const auto& [code, phase] : {
             std::pair{'S', SessionPhase::system_hours},
             std::pair{'Q', SessionPhase::market_hours},
             std::pair{'M', SessionPhase::after_market_hours},
             std::pair{'E', SessionPhase::after_system_hours},
             std::pair{'C', SessionPhase::closed},
         }) {
        event.back() = code;
        registry.apply(bytes(event));
        require(registry.phase() == phase, "wrong system phase");
        require_rejected(registry, bytes(event));
    }

    require(registry.resolve(0x2345) == nullptr, "closed session retained yesterday's locate");
    require_rejected(registry, bytes(directory));
    registry.apply(bytes(open));
    registry.apply(bytes(second));
    const auto* reused = registry.resolve(0x2345);
    require(reused && reused->dense_key == 0 && reused->padded_symbol == "XAPL    " &&
                reused->trading_state == TradingState::unknown &&
                registry.resolve(0x2346) == nullptr,
            "next session inherited a mapping, trading status, or dense key");
    require_rejected(registry, bytes(halt)); // Yesterday's stock at today's locate.
}

void verify_invalid_records() {
    SessionRegistry registry;
    require_rejected(registry, bytes(open).first(11));
    auto event = open;
    event[2] = 1;
    require_rejected(registry, bytes(event));
    require(registry.phase() == SessionPhase::awaiting_messages, "invalid event opened a session");

    registry.apply(bytes(open));
    require_rejected(registry, bytes(directory).first(38));
    require_rejected(registry, bytes(halt).first(24));
    auto invalid = directory;
    invalid[1] = invalid[2] = 0;
    require_rejected(registry, bytes(invalid));
    invalid = directory;
    invalid[11] = 0;
    require_rejected(registry, bytes(invalid));
    invalid = directory;
    invalid[0] = 'A';
    require_rejected(registry, bytes(invalid));
    require(registry.resolve(0x2345) == nullptr, "invalid directory changed the registry");
    event = open;
    event.back() = '?';
    require_rejected(registry, bytes(event));
    event.back() = 'Q';
    registry.apply(bytes(event));
    event.back() = 'S';
    require_rejected(registry, bytes(event));
    require(registry.phase() == SessionPhase::market_hours, "invalid event changed phase");
}

} // namespace

int main() {
    try {
        verify_session();
        verify_invalid_records();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
