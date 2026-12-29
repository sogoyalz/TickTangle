#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <span>
#include <string>
#include <string_view>

namespace ticktangle {

class FrameReader {
public:
    using Sink = std::function<void(std::span<const std::byte>)>;

    // The sink borrows each body only for the duration of its call.
    // A zero length is the BinaryFILE end marker. It emits no frame, and any
    // later byte is an error. The marker is optional.
    // Discard the reader if parsing or the sink throws.
    void consume(std::span<const std::byte> bytes, const Sink& sink);

    // Call at end of input. Throws if the stream ends inside a frame.
    void finish() const;

    // Context for the frame currently being read or passed to the sink.
    [[nodiscard]] std::string describe_error(std::string_view message) const;

private:
    static constexpr std::size_t max_body_bytes = 255;
    std::array<std::byte, max_body_bytes> body_{};
    std::uint64_t frame_offset_ = 0;
    std::uint64_t ordinal_ = 1;
    std::size_t length_bytes_read_ = 0;
    std::size_t body_bytes_expected_ = 0;
    std::size_t body_bytes_read_ = 0;
    bool ended_ = false;
};

} // namespace ticktangle
