#include "ticktangle/session_registry.hpp"

#include "ticktangle/itch_message.hpp"

#include <stdexcept>

namespace ticktangle {
namespace {

std::string read_stock(std::span<const std::byte> bytes) {
    std::string stock;
    for (const auto byte : bytes) {
        const auto value = std::to_integer<unsigned char>(byte);
        if (value < 0x20 || value > 0x7e) {
            throw std::runtime_error("invalid ITCH stock field");
        }
        stock.push_back(static_cast<char>(value));
    }
    if (stock.find_first_not_of(' ') == std::string::npos) {
        throw std::runtime_error("empty ITCH stock field");
    }
    return stock;
}

TradingState decode_trading_state(std::byte state) {
    switch (std::to_integer<char>(state)) {
    case 'H': return TradingState::halted;
    case 'P': return TradingState::paused;
    case 'Q': return TradingState::quotation_only;
    case 'T': return TradingState::trading;
    default: throw std::runtime_error("invalid ITCH trading state");
    }
}

} // namespace

void SessionRegistry::apply(std::span<const std::byte> body) {
    const auto header = decode_itch_header(body);
    const auto layout = itch_message_layout(header.message_type);
    if (layout.kind != MessageKind::session_control || body.size() != layout.body_bytes) {
        throw std::runtime_error("invalid ITCH session message type or length");
    }
    if (header.message_type == 'S') {
        if (header.stock_locate != 0) {
            throw std::runtime_error("invalid ITCH System Event locate");
        }
        apply_system_event(body[11]);
        return;
    }

    if (phase_ == SessionPhase::awaiting_messages || phase_ == SessionPhase::closed) {
        throw std::runtime_error("ITCH stock record outside a session");
    }
    if (header.stock_locate == 0) {
        throw std::runtime_error("invalid ITCH stock record locate");
    }

    const auto stock = read_stock(body.subspan(itch_header_bytes, 8));
    auto instrument = instruments_.find(header.stock_locate);
    if (header.message_type == 'H') {
        if (instrument == instruments_.end() || instrument->second.padded_symbol != stock) {
            throw std::runtime_error("ITCH Trading Action does not match the Stock Directory");
        }
        instrument->second.trading_state = decode_trading_state(body[19]);
        return;
    }

    if (instrument != instruments_.end()) {
        throw std::runtime_error("duplicate ITCH stock locate");
    }
    const auto [symbol, inserted] = registered_symbols_.insert(stock);
    if (!inserted) {
        throw std::runtime_error("duplicate ITCH stock symbol");
    }
    try {
        instruments_.try_emplace(
            header.stock_locate, Instrument{instruments_.size(), stock, TradingState::unknown});
    } catch (...) {
        registered_symbols_.erase(symbol);
        throw;
    }
}

const Instrument* SessionRegistry::resolve(std::uint16_t stock_locate) const {
    const auto instrument = instruments_.find(stock_locate);
    return instrument == instruments_.end() ? nullptr : &instrument->second;
}

void SessionRegistry::apply_system_event(std::byte event) {
    SessionPhase next;
    switch (std::to_integer<char>(event)) {
    case 'O':
        if (phase_ != SessionPhase::awaiting_messages && phase_ != SessionPhase::closed) {
            throw std::runtime_error("ITCH Start of Messages inside an active session");
        }
        phase_ = SessionPhase::receiving_messages;
        return;
    case 'S': next = SessionPhase::system_hours; break;
    case 'Q': next = SessionPhase::market_hours; break;
    case 'M': next = SessionPhase::after_market_hours; break;
    case 'E': next = SessionPhase::after_system_hours; break;
    case 'C': next = SessionPhase::closed; break;
    default: throw std::runtime_error("unknown ITCH System Event code");
    }

    if (phase_ == SessionPhase::awaiting_messages || next <= phase_) {
        throw std::runtime_error("out-of-order ITCH System Event");
    }
    if (next == SessionPhase::closed) {
        instruments_.clear();
        registered_symbols_.clear();
    }
    phase_ = next;
}

} // namespace ticktangle
