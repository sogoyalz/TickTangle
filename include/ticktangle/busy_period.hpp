#pragma once

#include "ticktangle/fifo_replay.hpp"

namespace ticktangle {

enum class QueueRole { completed_before_arrival, in_service, queued_ahead };

struct PrecedingJob {
    JobTiming timing;
    QueueRole role;
    std::uint64_t remaining_ns;
};

struct BusyPeriod {
    JobTiming barrier;
    std::uint64_t begin_ns;
    std::uint64_t target_only_finish_ns;
    std::vector<PrecedingJob> preceding;
};

// Index a complete shared replay. The timings must remain alive and unchanged
// while the index is used. Inspect a barrier without scanning other workers.
class BusyPeriodIndex {
public:
    explicit BusyPeriodIndex(std::span<const JobTiming> timings);

    [[nodiscard]] BusyPeriod trace(std::uint64_t barrier_ordinal) const;

private:
    std::span<const JobTiming> timings_;
    std::vector<std::size_t> previous_busy_;
};

} // namespace ticktangle
