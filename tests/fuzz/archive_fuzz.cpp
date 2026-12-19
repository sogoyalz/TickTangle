// Fuzz uncompressed, framed bytes. Rebuild the gzip envelope after mutation
// so a stale CRC cannot prevent exploration of late session boundaries.
#include "ticktangle/archive_quote_lifetimes.hpp"

#include <cstdlib>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <zlib.h>

namespace {

std::string gzip_wire(const std::uint8_t* data, std::size_t size) {
    z_stream stream{};
    if (deflateInit2(&stream, Z_NO_COMPRESSION, Z_DEFLATED, MAX_WBITS + 16, 8,
                     Z_DEFAULT_STRATEGY) != Z_OK) {
        std::abort();
    }
    std::string result(deflateBound(&stream, size), '\0');
    stream.next_in = const_cast<Bytef*>(data);
    stream.avail_in = static_cast<uInt>(size);
    stream.next_out = reinterpret_cast<Bytef*>(result.data());
    stream.avail_out = static_cast<uInt>(result.size());
    if (deflate(&stream, Z_FINISH) != Z_STREAM_END) {
        std::abort();
    }
    result.resize(stream.total_out);
    if (deflateEnd(&stream) != Z_OK) {
        std::abort();
    }
    return result;
}

void check(bool valid) {
    if (!valid) {
        std::abort();
    }
}

} // namespace

extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data, std::size_t size) {
    if (size == 0 || size > 8192) {
        return 0;
    }
    using namespace ticktangle;
    const auto bytes = gzip_wire(data, size);
    ArchiveQuoteLifetimes full;
    try {
        std::istringstream input(bytes);
        full = derive_archive_quote_lifetimes(input);
    } catch (const std::runtime_error&) {
        return 0;
    } catch (const std::invalid_argument&) {
        return 0;
    }

    std::map<std::uint16_t, const InstrumentQuoteLifetimes*> directory;
    std::map<std::uint16_t, std::size_t> emitted;
    for (const auto& instrument : full.instruments) {
        check(directory.emplace(instrument.stock_locate, &instrument).second);
    }
    std::size_t jobs = 0;
    ArchiveQuoteSink sink{
        [&](auto loc, const std::string& symbol) {
            check(directory.at(loc)->padded_symbol == symbol);
        },
        [&](const ReplayJob& job) {
            const auto& expected = full.jobs.at(jobs);
            check(expected.ordinal == job.ordinal && expected.stock_locate == job.stock_locate &&
                  expected.arrival_ns == job.arrival_ns && expected.message_type == job.message_type);
            return QuoteTiming{jobs++, job.ordinal, job.arrival_ns};
        },
        [&](auto loc, const QuoteVersion& version, QuoteTiming timing) {
            const auto& expected = directory.at(loc)->lifetimes.versions().at(emitted[loc]++);
            const auto& job = full.jobs.at(timing.job_index);
            check(job.stock_locate == loc && job.ordinal == version.barrier.ordinal &&
                  job.arrival_ns == version.barrier.time_ns && timing.finish_ns == job.ordinal &&
                  timing.isolated_finish_ns == job.arrival_ns);
            check(expected.barrier.ordinal == version.barrier.ordinal &&
                  expected.barrier.time_ns == version.barrier.time_ns &&
                  expected.prices == version.prices && expected.censor == version.censor &&
                  expected.successor.has_value() == version.successor.has_value() &&
                  version.successor.has_value() != version.censor.has_value());
            if (version.successor) {
                check(version.successor->ordinal > version.barrier.ordinal &&
                      version.successor->time_ns > version.barrier.time_ns &&
                      expected.successor->ordinal == version.successor->ordinal &&
                      expected.successor->time_ns == version.successor->time_ns);
            }
        }};
    std::istringstream replay(bytes);
    const auto streamed = derive_archive_quote_lifetimes(replay, &sink);
    check(jobs == full.jobs.size() && jobs == full.inventory.displayed_deltas &&
          streamed.jobs.empty() && streamed.instruments.size() == directory.size() &&
          streamed.inventory.messages_by_type == full.inventory.messages_by_type);
    for (const auto& instrument : streamed.instruments) {
        const auto loc = instrument.stock_locate;
        const auto& reference = directory.at(loc)->lifetimes;
        check(instrument.lifetimes.versions().empty() && emitted[loc] == reference.versions().size());
        for (std::size_t i = 0; i < quote_boundary_names.size(); ++i) {
            const auto reason = static_cast<QuoteBoundary>(i);
            check(reference.exclusions(reason) == instrument.lifetimes.exclusions(reason));
        }
    }
    return 0;
}
