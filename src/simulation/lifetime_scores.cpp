#include "ticktangle/lifetime_scores.hpp"

#include <algorithm>
#include <unordered_map>
#include <string_view>
#include <stdexcept>

namespace ticktangle {
namespace {

std::size_t find_timing_index(std::span<const JobTiming> timings, QuoteStamp stamp,
                             std::uint16_t locate) {
    const auto timing = std::ranges::lower_bound(
        timings, stamp.ordinal, {}, [](const JobTiming& row) { return row.job.ordinal; });
    if (timing == timings.end() || timing->job.ordinal != stamp.ordinal ||
        timing->job.stock_locate != locate || timing->job.arrival_ns != stamp.time_ns) {
        throw std::invalid_argument("quote label does not match a replay job");
    }
    return static_cast<std::size_t>(timing - timings.begin());
}

bool matches_job(const JobTiming& timing, const ReplayJob& job) {
    return timing.job.ordinal == job.ordinal && timing.job.arrival_ns == job.arrival_ns &&
           timing.job.stock_locate == job.stock_locate && timing.job.message_type == job.message_type &&
           timing.start_ns >= job.arrival_ns && timing.finish_ns > timing.start_ns;
}

} // namespace

QuoteOutcome classify_lifetime(std::uint64_t finish_ns, std::uint64_t isolated_finish_ns,
                               std::uint64_t deadline_ns) noexcept {
    if (finish_ns < deadline_ns) {
        return QuoteOutcome::on_time;
    }
    return isolated_finish_ns >= deadline_ns ? QuoteOutcome::intrinsic : QuoteOutcome::isolation_recoverable;
}

LifetimeScores score_lifetimes(
    const ArchiveQuoteLifetimes& archive, std::span<const JobTiming> timings,
    std::span<const JobTiming> isolated) {
    if (timings.size() != archive.jobs.size() || isolated.size() != timings.size()) {
        throw std::invalid_argument("queue timings do not cover the archive jobs");
    }
    std::unordered_map<std::uint16_t, std::size_t> owners;
    std::unordered_map<std::size_t, std::uint64_t> shared_ready, own_ready;
    for (std::size_t index = 0; index < timings.size(); ++index) {
        const auto& timing = timings[index];
        const auto& job = archive.jobs[index];
        const auto& own = isolated[index];
        if (!matches_job(timing, job) || !matches_job(own, job) ||
            (index > 0 && job.ordinal <= archive.jobs[index - 1].ordinal)) {
            throw std::invalid_argument("queue timing does not match archive job order");
        }
        if (!job.ordinal || !job.stock_locate ||
            std::string_view("AFECXDU").find(job.message_type) == std::string_view::npos ||
            (index && job.arrival_ns < archive.jobs[index - 1].arrival_ns) ||
            owners.emplace(job.stock_locate, timing.worker).first->second != timing.worker ||
            timing.start_ns != std::max(job.arrival_ns, shared_ready[timing.worker]) ||
            own.start_ns != std::max(job.arrival_ns, own_ready[job.stock_locate])) {
            throw std::invalid_argument("invalid FIFO recurrence or ownership");
        }
        shared_ready[timing.worker] = timing.finish_ns;
        own_ready[job.stock_locate] = own.finish_ns;
        if (own.worker != job.stock_locate || own.finish_ns > timing.finish_ns ||
            own.finish_ns - own.start_ns != timing.finish_ns - timing.start_ns) {
            throw std::invalid_argument("isolated timing disagrees with the paired replay");
        }
    }

    LifetimeScores scores;
    for (const auto& instrument : archive.instruments) {
        for (const auto& version : instrument.lifetimes.versions()) {
            const auto index = find_timing_index(timings, version.barrier, instrument.stock_locate);
            const auto& barrier = timings[index];
            if (!version.successor) {
                ++scores.censored;
                continue;
            }
            const auto successor_index =
                find_timing_index(timings, *version.successor, instrument.stock_locate);
            const auto& successor = timings[successor_index];
            const auto deadline = successor.job.arrival_ns;
            if (deadline <= barrier.job.arrival_ns || successor.job.ordinal <= barrier.job.ordinal) {
                throw std::invalid_argument("quote successor must follow its barrier");
            }
            const auto own_finish = isolated[index].finish_ns;
            const auto outcome = classify_lifetime(barrier.finish_ns, own_finish, deadline);
            scores.expired += outcome != QuoteOutcome::on_time;
            scores.intrinsic += outcome == QuoteOutcome::intrinsic;
            scores.isolation_recoverable += outcome == QuoteOutcome::isolation_recoverable;
            scores.eligible.push_back({instrument.stock_locate, barrier.job.ordinal,
                                       successor.job.ordinal, deadline - barrier.job.arrival_ns,
                                       barrier.finish_ns, own_finish,
                                       barrier.finish_ns - own_finish, outcome});
        }
    }
    return scores;
}

} // namespace ticktangle
