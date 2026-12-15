#include "ticktangle/gzip_archive.hpp"

#include "ticktangle/framing.hpp"

#include <array>
#include <istream>
#include <stdexcept>
#include <string>
#include <zlib.h>

namespace ticktangle {
namespace {

class GzipInflater {
public:
    GzipInflater() {
        if (inflateInit2(&stream, MAX_WBITS + 16) != Z_OK) {
            throw std::runtime_error("could not initialize gzip decompression");
        }
    }

    ~GzipInflater() { inflateEnd(&stream); }

    GzipInflater(const GzipInflater&) = delete;
    GzipInflater& operator=(const GzipInflater&) = delete;

    z_stream stream{};
};

} // namespace

void read_gzip_archive(std::istream& input, const ArchiveSink& sink) {
    GzipInflater inflater;
    auto& stream = inflater.stream;
    std::array<unsigned char, 32 * 1024> compressed{};
    std::array<unsigned char, 32 * 1024> decompressed{};
    FrameReader reader;
    bool saw_frame = false;
    const FrameReader::Sink validate_frame = [&](std::span<const std::byte> body) {
        try {
            const auto header = decode_itch_header(body);
            const auto layout = itch_message_layout(header.message_type);
            if (body.size() != layout.body_bytes) {
                throw std::runtime_error("invalid ITCH archive message length");
            }
            sink(header, layout.kind, body);
        } catch (const std::invalid_argument& error) {
            throw std::invalid_argument(reader.describe_error(error.what()));
        } catch (const std::runtime_error& error) {
            throw std::runtime_error(reader.describe_error(error.what()));
        }
        saw_frame = true;
    };

    std::uint64_t compressed_bytes_read = 0;
    const auto gzip_error = [&](std::string_view message) {
        return std::runtime_error("gzip archive at compressed byte position " +
                                  std::to_string(compressed_bytes_read - stream.avail_in) +
                                  ": " + std::string(message));
    };

    for (;;) {
        if (stream.avail_in == 0 && !input.eof()) {
            input.read(reinterpret_cast<char*>(compressed.data()), compressed.size());
            if (input.bad() || (input.fail() && !input.eof())) {
                throw gzip_error("could not read input");
            }
            stream.next_in = compressed.data();
            stream.avail_in = static_cast<uInt>(input.gcount());
            compressed_bytes_read += stream.avail_in;
        }

        stream.next_out = decompressed.data();
        stream.avail_out = static_cast<uInt>(decompressed.size());
        const int status = inflate(&stream, Z_NO_FLUSH);
        if (status == Z_BUF_ERROR && input.eof() && stream.avail_in == 0) {
            throw gzip_error("truncated member");
        }
        if (status != Z_OK && status != Z_STREAM_END) {
            throw gzip_error(
                std::string("invalid member: ") + (stream.msg ? stream.msg : "inflate failed"));
        }

        const auto produced = decompressed.size() - stream.avail_out;
        reader.consume(std::as_bytes(std::span{decompressed}).first(produced), validate_frame);
        if (status == Z_STREAM_END) {
            break;
        }
    }

    if (stream.avail_in != 0 || (!input.eof() && input.peek() != std::istream::traits_type::eof())) {
        throw gzip_error("unexpected bytes after gzip member");
    }
    if (input.bad() || (input.fail() && !input.eof())) {
        throw gzip_error("could not verify end of input");
    }
    reader.finish();
    if (!saw_frame) {
        throw std::runtime_error("gzip archive contains no ITCH frames");
    }
}

} // namespace ticktangle
