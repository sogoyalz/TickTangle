#include "ticktangle/paced_replay.hpp"

#include "dispatch_schedule.hpp"
#include "ticktangle/spsc_ring.hpp"

#include <algorithm>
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
using Clock = std::chrono::steady_clock;
using Nanoseconds = std::chrono::nanoseconds;
using TimePoint = std::chrono::time_point<Clock, Nanoseconds>;

TimePoint now_ns() noexcept {
    return std::chrono::time_point_cast<Nanoseconds>(Clock::now());
}

struct ReplayWorker {
    explicit ReplayWorker(std::size_t capacity) : ring(capacity) {}

    SpscRing ring;
    std::size_t completed_jobs = 0;
    std::optional<PacedReplayFailure> failure;
};

std::vector<OrderBook*> route_books(const InitializedReplayWindow& window,
                                    std::map<std::uint16_t, OrderBook>& books) {
    std::map<std::uint16_t, std::size_t> owners;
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
        const auto book = books.find(locate);
        if (book == books.end()) {
            throw std::invalid_argument("native replay job has no initialized book");
        }
        const auto [owner, inserted] = owners.try_emplace(locate, job.worker);
        if (!inserted && owner->second != job.worker) {
            throw std::invalid_argument("native replay book has multiple workers");
        }
        routed.push_back(&book->second);
    }
    return routed;
}

} // namespace

PacedReplayResult run_paced_replay(const InitializedReplayWindow& window, std::size_t ring_capacity,
                                  std::size_t max_timing_rows) {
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
    result.attempts.resize(std::min(result.planned_jobs, max_timing_rows));
    result.final_books = window.initial_books;
    const auto routed = route_books(window, result.final_books);

    std::vector<std::unique_ptr<ReplayWorker>> workers;
    workers.reserve(worker_count);
    for (std::size_t index = 0; index < worker_count; ++index) {
        workers.push_back(std::make_unique<ReplayWorker>(ring_capacity));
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
                    auto& timing = result.attempts[index];
                    timing.worker_start_ns = elapsed();
                    try {
                        routed[index]->apply(window.jobs[index].delta);
                    } catch (...) {
                        worker->failure = PacedReplayFailure{PacedReplayFailureReason::worker_error, index,
                                                             std::current_exception()};
                        failed.store(true, std::memory_order_release);
                        return;
                    }
                    timing.worker_finish_ns = elapsed();
                    ++worker->completed_jobs;
                } else if (draining) {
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

    const auto dispatch = detail::dispatch_schedule(
        window.jobs, result.attempts, wait_until, elapsed,
        [&](std::size_t index) -> SpscRing& { return workers[index]->ring; });
    closed.store(true, std::memory_order_release);
    for (auto& thread : threads) {
        thread.join();
    }
    result.published_jobs = dispatch.published_jobs;
    result.attempts.resize(dispatch.attempted_jobs);
    result.failure = dispatch.failure;
    if (result.failure && result.failure->reason == PacedReplayFailureReason::ring_full) {
        result.first_full_job = result.failure->job_index;
    }
    for (const auto& worker : workers) {
        result.completed_jobs += worker->completed_jobs;
        if (worker->failure && (!result.failure || worker->failure->job_index < result.failure->job_index)) {
            result.failure = worker->failure;
        }
    }
    if (!result.failure || result.failure->reason != PacedReplayFailureReason::worker_error) {
        if (const auto timing_failure = detail::audit_dispatch_timings(window.jobs, result.attempts,
                                                                       result.published_jobs)) {
            result.failure = timing_failure;
        } else if (result.completed_jobs != result.published_jobs) {
            result.failure = PacedReplayFailure{PacedReplayFailureReason::missing_completion, std::nullopt};
        }
    }
    return result;
}

} // namespace ticktangle
