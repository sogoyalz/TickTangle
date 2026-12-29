#include "ticktangle/itch_message.hpp"

#include <stdexcept>
#include <string>

namespace ticktangle {

MessageLayout itch_message_layout(std::uint8_t type) {
    using enum MessageKind;
    switch (type) {
    case 'S': return {session_control, 12}; // System event
    case 'R': return {session_control, 39}; // Stock directory
    case 'H': return {session_control, 25}; // Stock trading action
    case 'A': return {order_delta, 36};
    case 'F': return {order_delta, 40};
    case 'E': return {order_delta, 31};
    case 'C': return {order_delta, 36};
    case 'X': return {order_delta, 23};
    case 'D': return {order_delta, 19};
    case 'U': return {order_delta, 35};
    case 'Y': return {administrative, 20}; // Reg SHO restriction
    case 'L': return {administrative, 26}; // Market participant position
    case 'V': return {administrative, 35}; // MWCB decline levels
    case 'W': return {administrative, 12}; // MWCB status
    case 'K': return {administrative, 28}; // IPO quoting period update
    case 'J': return {administrative, 35}; // LULD auction collar
    case 'h': return {administrative, 21}; // Operational halt
    case 'N': return {administrative, 20}; // Retail price improvement indicator
    case 'O': return {administrative, 48}; // Direct listing price discovery
    case 'P': return {trade, 44}; // Non-displayed trade
    case 'Q': return {trade, 40}; // Cross trade
    case 'B': return {trade, 19}; // Broken trade
    case 'I': return {imbalance, 50}; // Net order imbalance indicator
    default: throw std::runtime_error("unknown ITCH 5.0 message type " + std::to_string(type));
    }
}

} // namespace ticktangle
