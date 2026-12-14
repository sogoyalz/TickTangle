#include "ticktangle/lifetime_scores.hpp"

#include <algorithm>
#include <stdexcept>

namespace ticktangle {
namespace {

const JobTiming& find_timing(std::span<const JobTiming> timings, QuoteStamp stamp,
                             std::uint16_t locate) {
    const auto timing = std::ranges::lower_bound(
        timings, stamp.ordinal, {}, [](const JobTiming& row) { return row.job.ordinal; });
    if (timing == timings.end() || timing->job.ordinal != stamp.ordinal ||
        timing->job.stock_locate != locate || timing->job.arrival_ns != stamp.time_ns) {
        throw std::invalid_argument("quote label does not match a replay job");
    }
    return *timing;
}

} // namespace

LifetimeScores score_lifetimes(
    const ArchiveQuoteLifetimes& archive, std::span<const JobTiming> timings) {
    if (timings.size() != archive.jobs.size()) {
        throw std::invalid_argument("queue timings do not cover the archive jobs");
    }
    for (std::size_t index = 0; index < timings.size(); ++index) {
        const auto& timing = timings[index];
        const auto& job = archive.jobs[index];
        if (timing.job.ordinal != job.ordinal || timing.job.arrival_ns != job.arrival_ns ||
            timing.job.stock_locate != job.stock_locate || timing.job.message_type != job.message_type ||
            timing.start_ns < job.arrival_ns || timing.finish_ns <= timing.start_ns ||
            (index > 0 && job.ordinal <= archive.jobs[index - 1].ordinal)) {
            throw std::invalid_argument("queue timing does not match archive job order");
        }
    }

    LifetimeScores scores;
    for (const auto& instrument : archive.instruments) {
        for (const auto& version : instrument.lifetimes.versions()) {
            const auto& barrier = find_timing(timings, version.barrier, instrument.stock_locate);
            if (!version.successor) {
                ++scores.censored;
                continue;
            }
            const auto& successor = find_timing(timings, *version.successor, instrument.stock_locate);
            const auto deadline = successor.job.arrival_ns;
            if (deadline <= barrier.job.arrival_ns || successor.job.ordinal <= barrier.job.ordinal) {
                throw std::invalid_argument("quote successor must follow its barrier");
            }
            const bool expired = barrier.finish_ns >= deadline;
            scores.eligible.push_back({instrument.stock_locate, barrier.job.ordinal,
                                       successor.job.ordinal, deadline - barrier.job.arrival_ns,
                                       barrier.finish_ns, expired});
            scores.expired += expired;
        }
    }
    return scores;
}

} // namespace ticktangle
