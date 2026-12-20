#include "ticktangle/measurement_clock.hpp"
#include "ticktangle/paced_replay.hpp"

#include "dispatch_schedule.hpp"
#include "ticktangle/spsc_ring.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <exception>
#include <latch>
#include <memory>
#include <stdexcept>
#include <thread>
#include <utility>

namespace ticktangle {
namespace {

using namespace std::chrono_literals;
using Clock = ticktangle::MeasurementClock;
using Nanoseconds = std::chrono::nanoseconds;
using TimePoint = std::chrono::time_point<Clock, Nanoseconds>;

TimePoint now_ns() noexcept {
    return std::chrono::time_point_cast<Nanoseconds>(Clock::now());
}

// Only the owning worker writes this stream during a trial. The producer
// writes its own rows, then joins the streams after all workers have drained.
struct WorkerProbe {
    std::uint64_t start_ns;
    std::uint64_t finish_ns;
};

struct ReplayWorker {
    explicit ReplayWorker(std::size_t capacity) : ring(capacity) {}

    SpscRing ring;
    std::vector<WorkerProbe> probes;
    std::size_t started = 0;
    std::size_t collected = 0;
    std::size_t completed_jobs = 0;
    std::uint64_t drain_ns = 0;
    std::optional<PacedReplayFailure> failure;
};

std::vector<OrderBook*> route_books(const InitializedReplayWindow& window,
                                    std::map<std::uint16_t, OrderBook>& books) {
    // A locate is 16 bits. Allocate only touched pages, and resolve each
    // book once against this trial's clone before starting any workers.
    struct Route {
        OrderBook* book = nullptr;
        std::size_t worker = 0;
    };
    using Page = std::array<Route, 256>;
    std::array<std::unique_ptr<Page>, 256> pages{};
    std::vector<OrderBook*> routed;
    routed.reserve(window.jobs.size());
    std::uint64_t previous_due = 0;
    std::uint64_t previous_ordinal = 0;
    for (const auto& job : window.jobs) {
        if (job.due_offset_ns < previous_due || job.ordinal <= previous_ordinal) {
            throw std::invalid_argument("native replay jobs are out of source order");
        }
        previous_due = job.due_offset_ns;
        previous_ordinal = job.ordinal;
        if (job.worker >= window.backlog_at_measurement.size()) {
            throw std::invalid_argument("native replay job has an invalid worker");
        }
        const auto locate = job.delta.header.stock_locate;
        auto& page = pages[locate >> 8];
        if (!page) page = std::make_unique<Page>();
        auto& route = (*page)[locate & 255];
        if (!route.book) {
            const auto book = books.find(locate);
            if (book == books.end()) {
                throw std::invalid_argument("native replay job has no initialized book");
            }
            route = {&book->second, job.worker};
        } else if (route.worker != job.worker) {
            throw std::invalid_argument("native replay book has multiple workers");
        }
        routed.push_back(route.book);
    }
    return routed;
}

} // namespace

PacedReplayResult run_paced_replay(const InitializedReplayWindow& window, std::size_t ring_capacity,
                                  std::size_t max_timing_rows, NativeTrialOptions options, ReplayProfile* profile) {
    const auto setup_start = profile ? now_ns() : TimePoint{};
    const auto worker_count = window.backlog_at_measurement.size();
    if (worker_count == 0 || std::cmp_greater(worker_count, std::latch::max()) ||
        window.first_measured_job >= window.jobs.size() || window.jobs.front().due_offset_ns != 0) {
        throw std::invalid_argument("invalid initialized native replay window");
    }
    const auto last_offset = window.jobs.back().due_offset_ns;
    if (!std::in_range<Nanoseconds::rep>(last_offset)) {
        throw std::invalid_argument("native replay due time exceeds the clock range");
    }

    PacedReplayResult result;
    result.planned_jobs = window.jobs.size();
    result.options = options;
    std::vector<detail::ProbeBlock> blocks;
    if (options.probe_stride == 1) {
        result.expected_probes = result.planned_jobs;
    } else if (options.probe_stride > 1) {
        blocks.resize(detail::ProbeBlock::count(window.jobs.size()));
        for (std::size_t i = 0; i < window.jobs.size(); ++i) {
            auto& block = blocks[i / detail::ProbeBlock::width];
            if (i % detail::ProbeBlock::width == 0) block.prefix = result.expected_probes;
            if (window.jobs[i].ordinal % options.probe_stride == 0) {
                block.mask |= detail::ProbeBlock::bit(i);
                if (result.expected_probes < max_timing_rows) result.sampled_indexes.push_back(i);
                ++result.expected_probes;
            }
        }
    }
    const detail::ProbePlan plan{options, blocks};
    result.attempts.resize(std::min(result.expected_probes, max_timing_rows));
    result.final_books = window.initial_books;
    const auto routed = route_books(window, result.final_books);

    std::vector<std::unique_ptr<ReplayWorker>> workers;
    workers.reserve(worker_count);
    for (std::size_t index = 0; index < worker_count; ++index) {
        workers.push_back(std::make_unique<ReplayWorker>(ring_capacity));
    }

    // Count only probes that fit the timing budget. A rejected ring push
    // does not generate a worker probe. No allocation occurs during service.
    if (!result.attempts.empty()) {
        std::vector<std::size_t> counts(worker_count);
        for (std::size_t slot = 0; slot < result.attempts.size(); ++slot) {
            const auto index = options.probe_stride == 1 ? slot : result.sampled_indexes[slot];
            ++counts[window.jobs[index].worker];
        }
        for (std::size_t i = 0; i < worker_count; ++i) {
            workers[i]->probes.resize(counts[i]);
        }
    }

    TimePoint origin;
    const auto elapsed = [&] {
        return static_cast<std::uint64_t>((now_ns() - origin).count());
    };
    std::latch ready(static_cast<std::ptrdiff_t>(worker_count));
    std::atomic<bool> closed{false};
    std::atomic<bool> failed{false};
    std::vector<std::jthread> threads;
    threads.reserve(worker_count);
    for (auto& state : workers) {
        threads.emplace_back([&, worker = state.get()](std::stop_token stop) {
            ready.count_down();
            for (;;) {
                // Observe closure before probing the ring so an empty
                // read after closure is guaranteed to include the final push.
                const bool draining = closed.load(std::memory_order_acquire) || stop.stop_requested();
                std::size_t index;
                if (worker->ring.try_pop(index)) {
                    WorkerProbe* probe = nullptr;
                    if (plan.selected(index)) {
                        probe = &worker->probes[worker->started++];
                        probe->start_ns = elapsed();
                    }
                    try {
                        if (!options.null_consumer) routed[index]->apply(window.jobs[index].delta);
                    } catch (...) {
                        worker->failure = PacedReplayFailure{PacedReplayFailureReason::worker_error, index,
                                                             std::current_exception()};
                        failed.store(true, std::memory_order_release);
                        return;
                    }
                    if (probe) probe->finish_ns = elapsed();
                    ++worker->completed_jobs;
                } else if (draining) {
                    // A stop request during thread construction can precede origin.
                    // A rejected first probe can close the ring during the lead.
                    if (!stop.stop_requested()) {
                        worker->drain_ns = (std::max(now_ns(), origin) - origin).count();
                    }
                    return;
                } else {
                    std::this_thread::yield();
                }
            }
        });
    }

    ready.wait();
    constexpr auto start_lead = 1ms;
    const auto ready_at = now_ns();
    if (ready_at > TimePoint::max() - start_lead ||
        ready_at + start_lead > TimePoint::max() - Nanoseconds(last_offset)) {
        throw std::invalid_argument("native replay due time exceeds the clock range");
    }
    origin = ready_at + start_lead;
    const auto wait_until = [&](std::uint64_t offset) {
        const auto due = origin + Nanoseconds(offset);
        constexpr auto spin_interval = 50us;
        while (!failed.load(std::memory_order_acquire)) {
            const auto now = now_ns();
            if (now >= due) {
                return true;
            }
            const auto remaining = due - now;
            if (remaining > spin_interval) {
                // Recheck worker failure during long gaps.
                constexpr Nanoseconds failure_poll = 10ms;
                std::this_thread::sleep_until(now + std::min(remaining - spin_interval, failure_poll));
            }
        }
        return false;
    };

    // Capacity trials share the same future start but never pace individual jobs.
    if (!options.paced) (void)wait_until(0);
    const auto dispatch = detail::dispatch_schedule(
        window.jobs, result.attempts, [&](std::uint64_t due) {
            return options.paced ? wait_until(due) : !failed.load(std::memory_order_acquire);
        }, elapsed,
        [&](std::size_t index) -> SpscRing& { return workers[index]->ring; }, plan);
    closed.store(true, std::memory_order_release);
    for (auto& thread : threads) {
        thread.join();
    }
    const auto joined = profile ? now_ns() : TimePoint{};
    result.published_jobs = dispatch.published_jobs;
    result.attempted_jobs = dispatch.attempted_jobs;
    if (options.probe_stride == 1) {
        result.attempts.resize(dispatch.attempted_jobs);
    } else {
        auto& indexes = result.sampled_indexes;
        indexes.erase(std::ranges::lower_bound(indexes, dispatch.attempted_jobs), indexes.end());
        result.attempts.resize(indexes.size());
    }
    result.failure = dispatch.failure;
    if (result.failure && result.failure->reason == PacedReplayFailureReason::ring_full) {
        result.first_full_job = result.failure->job_index;
    }
    // Each worker consumes a FIFO subsequence of the published prefix.
    // Read that stream in source order without storing a slot per probe.
    // Include the start of a throwing job, never a completion for that job
    // or any later job on its worker. Other workers still drain normally.
    for (std::size_t slot = 0; slot < result.attempts.size(); ++slot) {
        const auto index = options.probe_stride == 1 ? slot : result.sampled_indexes[slot];
        if (index >= result.published_jobs) break;
        auto& worker = *workers[window.jobs[index].worker];
        if (worker.collected == worker.started) continue;
        const auto& probe = worker.probes[worker.collected++];
        auto& row = result.attempts[slot];
        row.worker_start_ns = probe.start_ns;
        if (!worker.failure || worker.failure->job_index != index) {
            row.worker_finish_ns = probe.finish_ns;
        }
    }
    for (const auto& worker : workers) {
        result.completed_jobs += worker->completed_jobs;
        result.elapsed_ns = std::max(result.elapsed_ns, worker->drain_ns);
        if (worker->failure && (!result.failure || worker->failure->job_index < result.failure->job_index)) {
            result.failure = worker->failure;
        }
    }
    const auto collected = profile ? now_ns() : TimePoint{};
    if (!result.failure || result.failure->reason != PacedReplayFailureReason::worker_error) {
        if (const auto timing_failure = detail::audit_dispatch_timings(window.jobs, result.attempts,
                                                                       result.published_jobs, worker_count, plan)) {
            result.failure = timing_failure;
        } else if (result.completed_jobs != result.published_jobs) {
            result.failure = PacedReplayFailure{PacedReplayFailureReason::missing_completion, std::nullopt};
        }
    }
    if (profile) {
        const auto audited = now_ns();
        *profile = {};
        profile->setup_ns = (ready_at - setup_start).count();
        // Charge only the lead actually observed if we joined before the origin.
        const auto start = std::min(origin, joined);
        profile->lead_ns = (start - ready_at).count();
        profile->run_and_join_ns = (joined - start).count();
        profile->collect_ns = (collected - joined).count();
        profile->audit_ns = (audited - collected).count();
        profile->lookup_bytes = blocks.capacity() * sizeof(detail::ProbeBlock);
        profile->sampled_index_bytes = result.sampled_indexes.capacity() * sizeof(std::size_t);
        profile->output_bytes = result.attempts.capacity() * sizeof(NativeDispatchTiming);
        for (const auto& worker : workers) {
            profile->worker_probe_bytes += worker->probes.capacity() * sizeof(WorkerProbe);
        }
    }
    return result;
}

} // namespace ticktangle
