#include "ticktangle/paced_replay.hpp"
#include "ticktangle/spsc_ring.hpp"

#include "../../src/replay/dispatch_schedule.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {

using namespace ticktangle;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::logic_error(message);
    }
}

NativeReplayJob add(std::uint64_t ordinal, std::uint64_t due_ns, std::size_t worker,
                    std::uint16_t locate, std::uint64_t order_id) {
    return {ordinal, due_ns, worker,
            {{'A', locate, 0, due_ns}, AddOrder{order_id, OrderSide::buy, 10, {}, 100, {}}}};
}

void check_late_schedule() {
    const std::array jobs{add(1, 0, 0, 1, 1), add(2, 10, 0, 1, 2), add(3, 10, 1, 2, 1),
                          add(4, 20, 1, 2, 2), add(5, 100, 0, 1, 3)};
    std::array<NativeDispatchTiming, jobs.size()> timings{};
    std::array rings{SpscRing(4), SpscRing(4)};
    std::uint64_t now = 0;
    std::vector<std::uint64_t> waits;
    const auto progress = detail::dispatch_schedule(jobs, timings, [&](auto due) {
        waits.push_back(due);
        // Stall the dispatcher while the first job is still queued.
        now = waits.size() == 2 ? 40 : std::max(now, due);
        return true;
    }, [&] { return now; }, [&](auto worker) -> SpscRing& { return rings[worker]; });

    require(!progress.failure && progress.published_jobs == jobs.size() &&
                waits == std::vector<std::uint64_t>{0, 10, 10, 20, 100},
            "dispatcher moved a deadline after falling behind");
    require(timings[1].due_ns == 10 && timings[1].attempt_ns == 40 &&
                timings[2].due_ns == 10 && timings[2].attempt_ns == 40 &&
                timings[3].due_ns == 20 && timings[3].attempt_ns == 40 &&
                timings[4].due_ns == 100 && timings[4].attempt_ns == 100,
            "overdue jobs were spaced out or the next on-time job shifted");
    std::size_t index = 0;
    for (const std::size_t expected : {0, 1, 4}) {
        require(rings[0].try_pop(index) && index == expected, "worker zero lost source order");
    }
    for (const std::size_t expected : {2, 3}) {
        require(rings[1].try_pop(index) && index == expected, "worker one lost source order");
    }
}

void check_full_schedule() {
    const std::array jobs{add(1, 0, 0, 1, 1), add(2, 0, 1, 2, 1), add(3, 0, 0, 1, 2),
                          add(4, 0, 0, 1, 3), add(5, 1, 1, 2, 2)};
    std::array<NativeDispatchTiming, jobs.size()> timings{};
    std::array rings{SpscRing(2), SpscRing(2)};
    std::size_t waits = 0;
    const auto progress = detail::dispatch_schedule(jobs, timings, [&](auto) {
        ++waits;
        return true;
    }, [] { return 5; }, [&](auto worker) -> SpscRing& { return rings[worker]; });

    require(progress.failure && progress.failure->reason == PacedReplayFailureReason::ring_full &&
                progress.failure->job_index == 3 && progress.published_jobs == 3 &&
                progress.attempted_jobs == 4 && waits == 4 && timings[3].due_ns == 0 && timings[3].attempt_ns == 5 &&
                timings[3].before_publish_ns == 5 && !timings[3].worker_start_ns,
            "full dispatch failed to record the first rejected attempt and stop");
    std::size_t index = 0;
    require(rings[0].try_pop(index) && index == 0 && rings[0].try_pop(index) && index == 2 &&
                !rings[0].try_pop(index),
            "full queue changed the published prefix");
    require(rings[1].try_pop(index) && index == 1 && !rings[1].try_pop(index),
            "dispatcher attempted later jobs on another worker");
}

InitializedReplayWindow make_window() {
    InitializedReplayWindow window;
    window.initial_books.try_emplace(1, 1);
    window.initial_books.try_emplace(2, 2);
    window.initial_books.at(1).apply(add(1, 0, 0, 1, 50).delta);
    window.jobs = {add(2, 0, 0, 1, 1), {3, 0, 0, {{'D', 1, 0, 0}, DeleteOrder{1}}},
                   add(4, 0, 1, 2, 1), add(5, 3'000'000, 0, 1, 2)};
    window.first_measured_job = 1;
    window.backlog_at_measurement.resize(2);
    return window;
}

void check_live_pacing() {
    const auto window = make_window();
    const auto result = run_paced_replay(window, 4, window.jobs.size());
    require(result.valid() && !result.first_full_job && result.planned_jobs == window.jobs.size() &&
                result.published_jobs == window.jobs.size() && result.completed_jobs == window.jobs.size() &&
                result.attempts.size() == window.jobs.size(), "live replay did not drain every job");
    std::array<std::uint64_t, 2> last_finish{};
    std::uint64_t last_attempt = 0;
    for (std::size_t index = 0; index < window.jobs.size(); ++index) {
        const auto& job = window.jobs[index];
        const auto& timing = result.attempts[index];
        require(timing.due_ns == job.due_offset_ns && timing.due_ns <= timing.attempt_ns &&
                    last_attempt <= timing.attempt_ns && timing.attempt_ns <= timing.before_publish_ns &&
                    timing.worker_start_ns && timing.worker_finish_ns &&
                    timing.before_publish_ns <= *timing.worker_start_ns &&
                    last_finish[job.worker] <= *timing.worker_start_ns &&
                    *timing.worker_start_ns <= *timing.worker_finish_ns,
                "live timing violated the pacing or FIFO clock contract");
        last_attempt = timing.attempt_ns;
        last_finish[job.worker] = *timing.worker_finish_ns;
    }
    require(result.final_books.at(1).orders().contains(50) &&
                result.final_books.at(1).orders().contains(2) &&
                !result.final_books.at(1).orders().contains(1) &&
                result.final_books.at(2).orders().contains(1),
            "live replay lost the initialized state, owner routing, or tied update order");
    require(window.initial_books.at(1).orders().size() == 1 && window.initial_books.at(2).orders().empty(),
            "paced replay modified the initialized window");
}

void check_live_burst_drain() {
    auto window = make_window();
    window.first_measured_job = 0;
    window.jobs.clear();
    for (std::size_t index = 0; index < 2'048; ++index) {
        window.jobs.push_back(add(index + 1, 0, 0, 1, index + 1'000));
    }

    const auto result = run_paced_replay(window, 1);
    const auto published = result.first_full_job.value_or(window.jobs.size());
    require(result.valid() == !result.first_full_job && result.published_jobs == published &&
                result.completed_jobs == published &&
                result.attempts.size() == published + result.first_full_job.has_value(),
            "live burst did not finish exactly the published prefix");
    const auto& orders = result.final_books.at(1).orders();
    require(orders.size() == published + 1 && orders.contains(50),
            "live burst drain changed the initialized state or prefix length");
    for (std::size_t index = 0; index < published; ++index) {
        require(orders.contains(index + 1'000) && result.attempts[index].worker_finish_ns,
                "live burst drain lost a published job or completion timestamp");
    }
    // Where the worker falls behind, the exact cutoff depends on scheduling.
    if (result.first_full_job) {
        const auto& rejected = result.attempts.back();
        require(result.failure && result.failure->reason == PacedReplayFailureReason::ring_full &&
                    result.failure->job_index == result.first_full_job &&
                    !rejected.worker_start_ns && !rejected.worker_finish_ns,
                "rejected job appeared to run on the worker");
    }
}

void check_timing_capacity() {
    const auto window = make_window();
    for (const std::size_t capacity : {0, 3}) {
        const auto result = run_paced_replay(window, 4, capacity);
        require(!result.valid() && result.failure &&
                    result.failure->reason == PacedReplayFailureReason::timestamp_capacity &&
                    result.failure->job_index == capacity && !result.first_full_job &&
                    result.planned_jobs == window.jobs.size() && result.published_jobs == capacity &&
                    result.completed_jobs == capacity && result.attempts.size() == capacity,
                "overflowing the timestamp budget did not stop and drain the logged prefix");
        require(result.final_books.at(1).orders() == window.initial_books.at(1).orders() &&
                    result.final_books.at(2).orders().contains(1) == (capacity == 3),
                "an unlogged job changed the final books");
        for (const auto& timing : result.attempts) {
            require(timing.attempt_ns >= timing.due_ns && timing.worker_finish_ns,
                    "timestamp overflow erased the published prefix's diagnostics");
        }
    }
}

void check_worker_failure() {
    auto window = make_window();
    window.jobs[1].delta.update = DeleteOrder{999};
    const auto result = run_paced_replay(window, 4);
    require(!result.valid() && result.failure && result.failure->reason == PacedReplayFailureReason::worker_error &&
                result.failure->job_index == 1 && result.failure->worker_error &&
                result.completed_jobs < result.published_jobs && result.attempts.size() == result.published_jobs &&
                result.attempts[1].worker_start_ns && !result.attempts[1].worker_finish_ns &&
                result.final_books.at(1).orders().contains(1) && !result.final_books.at(1).orders().contains(2),
            "worker failure looked complete, hid its diagnostics, or continued mutating its book");
    try {
        std::rethrow_exception(result.failure->worker_error);
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::logic_error("worker diagnostic lost the original exception");
}

void check_timing_audit() {
    const std::array jobs{add(1, 0, 0, 1, 1), add(2, 10, 0, 1, 2)};
    const std::array<NativeDispatchTiming, 2> complete{{{0, 1, 2, 3, 4}, {10, 11, 12, 13, 14}}};
    require(!detail::audit_dispatch_timings(jobs, complete, 2), "complete timing rows failed audit");

    auto timings = complete;
    timings[1].worker_finish_ns.reset();
    const auto missing = detail::audit_dispatch_timings(jobs, timings, 2);
    require(missing && missing->reason == PacedReplayFailureReason::missing_completion && missing->job_index == 1,
            "a missing worker finish passed audit");
    const auto dropped = detail::audit_dispatch_timings(jobs, std::span{complete}.first(1), 2);
    require(dropped && dropped->reason == PacedReplayFailureReason::missing_completion && dropped->job_index == 1,
            "a dropped timing row passed audit");

    timings = complete;
    timings[1].worker_finish_ns = 12;
    const auto backwards = detail::audit_dispatch_timings(jobs, timings, 2);
    require(backwards && backwards->reason == PacedReplayFailureReason::invalid_timestamp &&
                backwards->job_index == 1,
            "a backwards worker timestamp passed audit");
    timings[1].worker_start_ns.reset();
    timings[1].worker_finish_ns.reset();
    require(!detail::audit_dispatch_timings(jobs, timings, 1),
            "a recorded full-ring attempt required worker timestamps");
}

template <typename Modify>
void check_rejected(Modify modify, const char* message) {
    auto window = make_window();
    modify(window);
    try {
        (void)run_paced_replay(window, 4);
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::logic_error(message);
}

} // namespace

int main() {
    try {
        check_late_schedule();
        check_full_schedule();
        check_live_pacing();
        check_live_burst_drain();
        check_timing_capacity();
        check_worker_failure();
        check_timing_audit();
        check_rejected([](auto& window) { window.jobs[1].worker = 1; }, "split book ownership accepted");
        check_rejected([](auto& window) { window.jobs[1].due_offset_ns = 1; }, "inverted due time accepted");
        check_rejected([](auto& window) { window.jobs[1].ordinal = 2; }, "invalid source order accepted");
        check_rejected([](auto& window) {
            window.jobs.back().due_offset_ns = std::numeric_limits<std::uint64_t>::max();
        }, "unrepresentable due time accepted");
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
