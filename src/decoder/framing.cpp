#include "ticktangle/framing.hpp"
#include "ticktangle/itch_header.hpp"

#include <algorithm>
#include <stdexcept>

namespace ticktangle {

void FrameReader::consume(std::span<const std::byte> bytes, const Sink& sink) {
    while (!bytes.empty()) {
        if (ended_) {
            throw std::runtime_error(describe_error("unexpected bytes after the end marker"));
        }
        if (length_bytes_read_ < 2) {
            body_bytes_expected_ =
                (body_bytes_expected_ << 8) | std::to_integer<unsigned>(bytes.front());
            ++length_bytes_read_;
            bytes = bytes.subspan(1);
            if (length_bytes_read_ == 2 && body_bytes_expected_ == 0) {
                ended_ = true;
                length_bytes_read_ = 0;
                continue;
            }
            if (length_bytes_read_ == 2 &&
                (body_bytes_expected_ < itch_header_bytes || body_bytes_expected_ > max_body_bytes)) {
                throw std::runtime_error(describe_error("invalid ITCH frame body length"));
            }
            continue;
        }

        const auto count = std::min(bytes.size(), body_bytes_expected_ - body_bytes_read_);
        std::copy_n(bytes.begin(), count, body_.begin() + body_bytes_read_);
        body_bytes_read_ += count;
        bytes = bytes.subspan(count);
        if (body_bytes_read_ == body_bytes_expected_) {
            sink(std::span{body_}.first(body_bytes_read_));
            frame_offset_ += 2 + body_bytes_expected_;
            ++ordinal_;
            length_bytes_read_ = 0;
            body_bytes_expected_ = 0;
            body_bytes_read_ = 0;
        }
    }
}

void FrameReader::finish() const {
    if (length_bytes_read_ != 0) {
        throw std::runtime_error(describe_error("incomplete ITCH frame at end of input"));
    }
}

std::string FrameReader::describe_error(std::string_view message) const {
    std::string type = "unknown";
    if (body_bytes_read_ > 0) {
        const auto byte = std::to_integer<unsigned>(body_.front());
        if (byte >= 0x21 && byte <= 0x7e) {
            type = static_cast<char>(byte);
        } else {
            constexpr std::string_view hex = "0123456789abcdef";
            type = {'0', 'x', hex[byte >> 4], hex[byte & 0x0f]};
        }
    }
    return "ITCH record " + std::to_string(ordinal_) + " at uncompressed byte offset " +
           std::to_string(frame_offset_) + " (type " + type + "): " + std::string(message);
}

} // namespace ticktangle
