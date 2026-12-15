#pragma once

#include "ticktangle/archive_quote_lifetimes.hpp"
#include "ticktangle/fifo_replay.hpp"

namespace ticktangle {

enum class QuoteOutcome { on_time, intrinsic, isolation_recoverable };

[[nodiscard]] QuoteOutcome classify_lifetime(std::uint64_t finish_ns, std::uint64_t isolated_finish_ns,
                                             std::uint64_t deadline_ns) noexcept;

struct LifetimeScore {
    std::uint16_t stock_locate;
    std::uint64_t barrier_ordinal;
    std::uint64_t successor_ordinal;
    std::uint64_t lifetime_ns;
    std::uint64_t finish_ns;
    std::uint64_t isolated_finish_ns;
    std::uint64_t isolation_delay_ns;
    QuoteOutcome outcome;

    [[nodiscard]] bool expired() const noexcept { return outcome != QuoteOutcome::on_time; }
};

struct LifetimeScores {
    std::vector<LifetimeScore> eligible;
    std::size_t expired = 0;
    std::size_t censored = 0;
    std::size_t intrinsic = 0;
    std::size_t isolation_recoverable = 0;
};

// Join offline labels to the timings of an already completed simulation.
[[nodiscard]] LifetimeScores score_lifetimes(
    const ArchiveQuoteLifetimes& archive, std::span<const JobTiming> timings,
    std::span<const JobTiming> isolated);

} // namespace ticktangle
