#pragma once

#include "ticktangle/itch_message.hpp"

#include <functional>
#include <iosfwd>

namespace ticktangle {

using ArchiveSink =
    std::function<void(const ItchHeader&, MessageKind, std::span<const std::byte>)>;

// Stream exactly one gzip member from a binary input and verify its trailer,
// all frame boundaries, and all common headers and message lengths.
// The sink borrows each body only for the call. Its results are provisional:
// publish or score them only after this function returns successfully.
void read_gzip_archive(std::istream& input, const ArchiveSink& sink);

} // namespace ticktangle
