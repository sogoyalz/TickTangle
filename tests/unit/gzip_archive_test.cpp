#include "ticktangle/gzip_archive.hpp"
#include "ticktangle/session_inventory.hpp"

#include <array>
#include <iostream>
#include <numeric>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include "../support/gzip_fixture.hpp"

namespace {

using ticktangle::MessageKind;
using ticktangle::test::gzip;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::logic_error(message);
    }
}

std::string frame(char type, unsigned char body_bytes) {
    std::string bytes(2 + body_bytes, '\0');
    bytes[1] = static_cast<char>(body_bytes);
    bytes[2] = type;
    return bytes;
}

void read(const std::string& archive, const ticktangle::ArchiveSink& sink) {
    std::istringstream input(archive, std::ios::binary);
    ticktangle::read_gzip_archive(input, sink);
}

void require_rejected(const std::string& archive, std::string_view diagnostic = {}) {
    try {
        read(archive, [](const auto&, auto, auto) {});
    } catch (const std::runtime_error& error) {
        require(std::string_view(error.what()).find(diagnostic) != std::string_view::npos,
                "archive error did not report the expected context");
        return;
    }
    throw std::logic_error("invalid archive accepted");
}

void verify_inventory() {
    struct ExpectedRecord {
        char type;
        unsigned char bytes;
        MessageKind kind;
    };
    using enum MessageKind;
    constexpr std::array inventory{
        ExpectedRecord{'S', 12, session_control},
        ExpectedRecord{'R', 39, session_control},
        ExpectedRecord{'H', 25, session_control},
        ExpectedRecord{'A', 36, order_delta},
        ExpectedRecord{'F', 40, order_delta},
        ExpectedRecord{'E', 31, order_delta},
        ExpectedRecord{'C', 36, order_delta},
        ExpectedRecord{'X', 23, order_delta},
        ExpectedRecord{'D', 19, order_delta},
        ExpectedRecord{'U', 35, order_delta},
        ExpectedRecord{'Y', 20, administrative},
        ExpectedRecord{'L', 26, administrative},
        ExpectedRecord{'V', 35, administrative},
        ExpectedRecord{'W', 12, administrative},
        ExpectedRecord{'K', 28, administrative},
        ExpectedRecord{'J', 35, administrative},
        ExpectedRecord{'h', 21, administrative},
        ExpectedRecord{'N', 20, administrative},
        ExpectedRecord{'O', 48, administrative},
        ExpectedRecord{'P', 44, trade},
        ExpectedRecord{'Q', 40, trade},
        ExpectedRecord{'B', 19, trade},
        ExpectedRecord{'I', 50, imbalance},
    };
    constexpr std::size_t repeats = 200; // Cross input and inflate buffer boundaries.
    std::string payload;
    for (std::size_t repeat = 0; repeat < repeats; ++repeat) {
        for (const auto& record : inventory) {
            payload += frame(record.type, record.bytes);
        }
    }
    std::size_t records = 0;
    read(gzip(payload), [&](const auto& header, auto kind, auto body) {
        const auto& expected = inventory[records % inventory.size()];
        require(header.message_type == expected.type && kind == expected.kind &&
                    body.size() == expected.bytes,
                "wrong type, length or classification in archive");
        ++records;
    });
    require(records == repeats * inventory.size(), "wrong number of classified frames");
    const auto context = "ITCH record " + std::to_string(records + 1) +
                         " at uncompressed byte offset " + std::to_string(payload.size());
    require_rejected(gzip(payload + frame('?', 12)), context + " (type ?): unknown ITCH");
    require_rejected(gzip(payload + frame('A', 36).substr(0, 3)),
                     context + " (type A): incomplete ITCH frame");
}

void verify_integrity_failures() {
    const auto payload = frame('P', 44);
    const auto good = gzip(payload);

    // Each strict prefix cuts through the gzip header, payload, or trailer.
    for (std::size_t size = 0; size < good.size(); ++size) {
        require_rejected(good.substr(0, size));
    }
    auto bad_crc = good;
    bad_crc[bad_crc.size() - 8] ^= 1;
    require_rejected(bad_crc);
    auto bad_size = good;
    bad_size[bad_size.size() - 4] ^= 1;
    require_rejected(bad_size);
    require_rejected(good + 'x');
    require_rejected(good + good);
    require_rejected(gzip(""));
    require_rejected(gzip(payload.substr(0, 1)),
                     "ITCH record 1 at uncompressed byte offset 0 (type unknown): incomplete");
    require_rejected(gzip(payload.substr(0, payload.size() - 1)));
    require_rejected(gzip(payload + frame('?', 12)));
    require_rejected(gzip(frame('P', 43)));
}

ticktangle::SessionInventory reconcile(const std::string& archive) {
    std::istringstream input(archive, std::ios::binary);
    return ticktangle::reconcile_session_inventory(input);
}

void require_no_inventory(const std::string& archive) {
    try {
        (void)reconcile(archive);
    } catch (const std::runtime_error&) {
        return;
    }
    throw std::logic_error("invalid session produced an inventory");
}

void verify_session_inventory() {
    auto open = frame('S', 12);
    open.back() = 'O';
    auto close = open;
    close.back() = 'C';
    auto directory = frame('R', 39);
    directory[4] = 1;
    directory.replace(13, 8, "AAPL    ");
    auto add = frame('A', 36);
    add[4] = 1;
    add[21] = 'B';
    add.replace(26, 8, "AAPL    ");
    const auto trade = frame('P', 44);
    const auto administrative = frame('W', 12);
    const auto payload = open + directory + add + trade + administrative + close;

    const auto inventory = reconcile(gzip(payload));
    const auto& counts = inventory.messages_by_type;
    require(inventory.total_messages == 6 && inventory.registered_instruments == 1 &&
                inventory.displayed_deltas == 1 && counts['S'] == 2 && counts['R'] == 1 &&
                counts['A'] == 1 && counts['P'] == 1 && counts['W'] == 1 &&
                std::accumulate(counts.begin(), counts.end(), std::uint64_t{0}) ==
                    inventory.total_messages,
            "inventory counts did not reconcile");

    const std::string end_marker(2, '\0');
    require(reconcile(gzip(payload + end_marker)).total_messages == 6,
            "end-of-session marker changed the inventory");
    require_no_inventory(gzip(end_marker));
    require_no_inventory(gzip(payload + end_marker + end_marker));
    require_no_inventory(gzip(open + end_marker + close));
    require_no_inventory(gzip(open + directory + add));
    require_no_inventory(gzip(directory + close));
    require_no_inventory(gzip(open + add + close));
    require_no_inventory(gzip(payload + open + close));
    require_no_inventory(gzip(open + directory + directory + close));
    add[26] = 'X';
    require_no_inventory(gzip(open + directory + add + close));

    auto bad_trailer = gzip(payload);
    bad_trailer[bad_trailer.size() - 8] ^= 1;
    require_no_inventory(bad_trailer);
}

} // namespace

int main() {
    try {
        verify_inventory();
        verify_integrity_failures();
        verify_session_inventory();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
