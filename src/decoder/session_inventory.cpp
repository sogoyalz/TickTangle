push #include "ticktangle/session_inventory.hpp"

#include "ticktangle/gzip_archive.hpp"
#include "ticktangle/order_delta.hpp"
#include "ticktangle/session_registry.hpp"

#include <algorithm>
#include <stdexcept>

namespace ticktangle {

SessionInventory reconcile_session_inventory(std::istream& archive) {
    SessionInventory inventory;
    SessionRegistry registry;

    read_gzip_archive(archive, [&](const ItchHeader& header, MessageKind kind, auto body) {
        const auto phase = registry.phase();
        if (phase == SessionPhase::closed ||
            (phase == SessionPhase::awaiting_messages && header.message_type != 'S')) {
            throw std::runtime_error("ITCH frame outside archive session boundaries");
        }

        if (kind == MessageKind::session_control) {
            registry.apply(body);
            if (header.message_type == 'R') {
                ++inventory.registered_instruments;
            }
        } else if (kind == MessageKind::order_delta) {
            const auto* instrument = registry.resolve(header.stock_locate);
            if (!instrument) {
                throw std::runtime_error("order delta has no session directory entry");
            }
            const auto delta = decode_order_delta(body);
            if (const auto* add = std::get_if<AddOrder>(&delta.update);
                add && !std::ranges::equal(add->padded_stock, instrument->padded_symbol)) {
                throw std::runtime_error("order stock disagrees with session directory");
            }
            ++inventory.displayed_deltas;
        }

        ++inventory.messages_by_type[header.message_type];
        ++inventory.total_messages;
    });

    if (registry.phase() != SessionPhase::closed) {
        throw std::runtime_error("ITCH archive missing End of Messages");
    }
    return inventory;
}

} // namespace ticktangle
