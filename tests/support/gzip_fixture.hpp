#pragma once

#include <stdexcept>
#include <string>
#include <zlib.h>

namespace ticktangle::test {

inline std::string gzip(std::string payload) {
    z_stream stream{};
    if (deflateInit2(&stream, Z_NO_COMPRESSION, Z_DEFLATED, MAX_WBITS + 16,
                     8, Z_DEFAULT_STRATEGY) != Z_OK) {
        throw std::runtime_error("fixture compressor initialization failed");
    }
    std::string result(deflateBound(&stream, payload.size()), '\0');
    stream.next_in = reinterpret_cast<Bytef*>(payload.data());
    stream.avail_in = static_cast<uInt>(payload.size());
    stream.next_out = reinterpret_cast<Bytef*>(result.data());
    stream.avail_out = static_cast<uInt>(result.size());
    const auto status = deflate(&stream, Z_FINISH);
    const auto produced = stream.total_out;
    deflateEnd(&stream);
    if (status != Z_STREAM_END) {
        throw std::runtime_error("fixture compression failed");
    }
    result.resize(produced);
    return result;
}

} // namespace ticktangle::test
