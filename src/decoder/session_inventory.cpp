#include "ticktangle/session_inventory.hpp"

#include <algorithm>
#include <stdexcept>

namespace ticktangle {

SessionInventory read_session_archive(std::istream& archive, const SessionSink& sink,
                                      MarketHoursRequirement market_hours) {
    SessionInventory inventory;
    SessionRegistry registry;
    bool saw_market_open = false;
    bool saw_market_close = false;

    read_gzip_archive(archive, [&](const ItchHeader& header, MessageKind kind, auto body) {
        const auto phase = registry.phase();
        if (phase == SessionPhase::closed ||
            (phase == SessionPhase::awaiting_messages && header.message_type != 'S')) {
            throw std::runtime_error("ITCH frame outside archive session boundaries");
        }

        std::optional<OrderDelta> delta;
        if (kind == MessageKind::session_control) {
            registry.apply(body);
            if (header.message_type == 'R') {
                ++inventory.registered_instruments;
            }
            if (header.message_type == 'S' && market_hours == MarketHoursRequirement::required) {
                const auto event = body[11];
                saw_market_open |= event == std::byte{'Q'};
                saw_market_close |= event == std::byte{'M'};
                if (event == std::byte{'C'} && !saw_market_open) {
                    throw std::runtime_error("incomplete scoring session: missing Start of Market Hours (S/Q)");
                }
                if (event == std::byte{'C'} && !saw_market_close) {
                    throw std::runtime_error("incomplete scoring session: missing End of Market Hours (S/M)");
                }
            }
        } else if (kind == MessageKind::order_delta) {
            const auto* instrument = registry.resolve(header.stock_locate);
            if (!instrument) {
                throw std::runtime_error("order delta has no session directory entry");
            }
            delta = decode_order_delta(body);
            if (const auto* add = std::get_if<AddOrder>(&delta->update);
                add && !std::ranges::equal(add->padded_stock, instrument->padded_symbol)) {
                throw std::runtime_error("order stock disagrees with session directory");
            }
            ++inventory.displayed_deltas;
        }

        ++inventory.messages_by_type[header.message_type];
        ++inventory.total_messages;
        if (sink) {
            sink(inventory.total_messages, header, body, registry, delta);
        }
    });

    if (registry.phase() != SessionPhase::closed) {
        throw std::runtime_error("ITCH archive missing End of Messages after record " +
                                 std::to_string(inventory.total_messages));
    }
    return inventory;
}

SessionInventory reconcile_session_inventory(std::istream& archive) {
    return read_session_archive(archive, {});
}

} // namespace ticktangle
