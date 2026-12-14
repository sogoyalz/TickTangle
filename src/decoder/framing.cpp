#include "ticktangle/framing.hpp"
#include "ticktangle/itch_header.hpp"

#include <algorithm>
#include <stdexcept>

namespace ticktangle {

void FrameReader::consume(std::span<const std::byte> bytes, const Sink& sink) {
    while (!bytes.empty()) {
        if (length_bytes_read_ < 2) {
            body_bytes_expected_ =
                (body_bytes_expected_ << 8) | std::to_integer<unsigned>(bytes.front());
            ++length_bytes_read_;
            bytes = bytes.subspan(1);
            if (length_bytes_read_ == 2 &&
                (body_bytes_expected_ < itch_header_bytes || body_bytes_expected_ > max_body_bytes)) {
                throw std::runtime_error("invalid ITCH frame body length");
            }
            continue;
        }

        const auto count = std::min(bytes.size(), body_bytes_expected_ - body_bytes_read_);
        std::copy_n(bytes.begin(), count, body_.begin() + body_bytes_read_);
        body_bytes_read_ += count;
        bytes = bytes.subspan(count);
        if (body_bytes_read_ == body_bytes_expected_) {
            sink(std::span{body_}.first(body_bytes_read_));
            length_bytes_read_ = 0;
            body_bytes_expected_ = 0;
            body_bytes_read_ = 0;
        }
    }
}

void FrameReader::finish() const {
    if (length_bytes_read_ != 0) {
        throw std::runtime_error("incomplete ITCH frame at end of input");
    }
}

} // namespace ticktangle
