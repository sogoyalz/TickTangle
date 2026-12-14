#pragma once

#include "ticktangle/archive_quote_lifetimes.hpp"
#include "ticktangle/fifo_replay.hpp"

namespace ticktangle {

struct LifetimeScore {
    std::uint16_t stock_locate;
    std::uint64_t barrier_ordinal;
    std::uint64_t successor_ordinal;
    std::uint64_t lifetime_ns;
    std::uint64_t finish_ns;
    bool expired;
};

struct LifetimeScores {
    std::vector<LifetimeScore> eligible;
    std::size_t expired = 0;
    std::size_t censored = 0;
};

// Join offline labels to the timings of an already completed simulation.
[[nodiscard]] LifetimeScores score_lifetimes(
    const ArchiveQuoteLifetimes& archive, std::span<const JobTiming> timings);

} // namespace ticktangle
