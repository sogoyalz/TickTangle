#include "ticktangle/framing.hpp"
#include "ticktangle/itch_message.hpp"
#include "ticktangle/order_delta.hpp"
#include "ticktangle/session_inventory.hpp"
#include "ticktangle/session_registry.hpp"

#include <cstdlib>
#include <numeric>
#include <sstream>
#include <stdexcept>

extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data, std::size_t size) {
    if (size == 0 || size > 4096) {
        return 0;
    }

    try {
        if (size >= 2 && data[0] == 0x1f && data[1] == 0x8b) {
            std::istringstream archive(std::string(reinterpret_cast<const char*>(data), size));
            const auto receipt = ticktangle::reconcile_session_inventory(archive);
            const auto& counts = receipt.messages_by_type;
            const auto orders = counts['A'] + counts['F'] + counts['E'] + counts['C'] +
                                counts['X'] + counts['D'] + counts['U'];
            if (std::accumulate(counts.begin(), counts.end(), std::uint64_t{0}) !=
                    receipt.total_messages ||
                counts['R'] != receipt.registered_instruments || orders != receipt.displayed_deltas) {
                std::abort();
            }
        } else {
            ticktangle::FrameReader reader;
            ticktangle::SessionRegistry registry;
            const auto bytes = std::as_bytes(std::span{data, size});
            const ticktangle::FrameReader::Sink sink = [&](auto body) {
                const auto header = ticktangle::decode_itch_header(body);
                const auto layout = ticktangle::itch_message_layout(header.message_type);
                if (layout.body_bytes != body.size()) {
                    return;
                }
                if (layout.kind == ticktangle::MessageKind::session_control) {
                    registry.apply(body);
                } else if (layout.kind == ticktangle::MessageKind::order_delta) {
                    (void)ticktangle::decode_order_delta(body);
                }
            };
            reader.consume(bytes.first(size / 2), sink);
            reader.consume(bytes.subspan(size / 2), sink);
            reader.finish();
        }
    } catch (const std::runtime_error&) {
        // Invalid wire data is an expected input.
    }
    return 0;
}
