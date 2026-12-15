#include "ticktangle/native_replay_window.hpp"

#include "ticktangle/fifo_clock.hpp"
#include "ticktangle/session_inventory.hpp"

#include <algorithm>
#include <optional>

namespace ticktangle {

bool InitializedReplayWindow::modeled_prefix_converged() const noexcept {
    return std::ranges::all_of(backlog_at_measurement, [](const WorkerBacklog& backlog) {
        return backlog.full_prefix_ns == backlog.warmup_only_ns;
    });
}

InitializedReplayWindow prepare_native_replay_window(
    std::istream& archive, std::uint64_t warmup_begin_ns, ReplayWindow measurement,
    std::span<const std::size_t> owners, std::size_t worker_count,
    std::uint64_t modeled_cost_ns, std::size_t max_jobs) {
    if (warmup_begin_ns > measurement.begin_ns || measurement.begin_ns >= measurement.end_ns ||
        worker_count == 0 || modeled_cost_ns == 0 || max_jobs == 0) {
        throw std::invalid_argument("invalid native replay window or service settings");
    }

    InitializedReplayWindow result;
    std::map<std::uint16_t, OrderBook> books;
    std::vector<std::uint64_t> full(worker_count), warmup(worker_count);
    std::optional<std::uint64_t> previous_ns, origin_ns;
    bool checkpoint_copied = false;

    (void)read_session_archive(archive, [&](std::uint64_t ordinal, const ItchHeader& header,
                                           auto, const SessionRegistry&,
                                           const std::optional<OrderDelta>& delta) {
        const auto arrival = header.timestamp_ns;
        if (previous_ns && arrival < *previous_ns) {
            throw std::runtime_error("archive timestamp inversion");
        }
        previous_ns = arrival;
        if (!checkpoint_copied && arrival >= warmup_begin_ns) {
            result.initial_books = books;
            checkpoint_copied = true;
        }

        const auto locate = header.stock_locate;
        if (header.message_type == 'R') {
            books.try_emplace(locate, locate);
            if (checkpoint_copied && arrival < measurement.end_ns) {
                result.initial_books.try_emplace(locate, locate);
            }
        }
        if (!delta) {
            return;
        }
        books.at(locate).apply(*delta);
        if (arrival >= measurement.end_ns) {
            return;
        }
        if (locate >= owners.size() || owners[locate] >= worker_count) {
            throw std::invalid_argument("missing or invalid owner for native replay job");
        }
        const auto worker = owners[locate];
        if (arrival < measurement.begin_ns) {
            full[worker] = checked_fifo_finish(std::max(full[worker], arrival), modeled_cost_ns);
            if (arrival >= warmup_begin_ns) {
                warmup[worker] = checked_fifo_finish(std::max(warmup[worker], arrival), modeled_cost_ns);
                ++result.first_measured_job;
            }
        }
        if (arrival >= warmup_begin_ns) {
            if (result.jobs.size() == max_jobs) {
                throw std::runtime_error("native replay window exceeds its job limit");
            }
            if (!origin_ns) {
                origin_ns = arrival;
            }
            result.jobs.push_back({ordinal, arrival - *origin_ns, worker, *delta});
        }
    }, MarketHoursRequirement::required);

    if (result.first_measured_job == result.jobs.size()) {
        throw std::invalid_argument("native replay window has no measured jobs");
    }
    for (std::size_t worker = 0; worker < worker_count; ++worker) {
        const auto remaining = [&](std::uint64_t ready) {
            return ready > measurement.begin_ns ? ready - measurement.begin_ns : 0;
        };
        result.backlog_at_measurement.push_back({remaining(full[worker]), remaining(warmup[worker])});
    }
    return result;
}

} // namespace ticktangle
