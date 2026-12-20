#include "ticktangle/measurement_clock.hpp"
#include "ticktangle/paced_replay.hpp"
#include "ticktangle/spsc_ring.hpp"

#include "../../src/replay/dispatch_schedule.hpp"

#include <algorithm>
#include <array>
#include <chrono>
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

void check_sparse_routing() {
    InitializedReplayWindow w;
    w.backlog_at_measurement.resize(2);
    for (std::uint16_t loc : std::array<std::uint16_t, 5>{1, 255, 256, 257, 65535}) {
        w.initial_books.try_emplace(loc, loc);
        w.jobs.push_back(add(w.jobs.size()+1, 0, w.jobs.size()%2, loc, 1));
    }
    w.jobs.push_back(add(6, 0, 0, 1, 2));
    for (auto stride : {0u, 1u, 2u}) {
        const auto r = run_paced_replay(w, 8, 6, {stride, false, false});
        require(r.valid(), "sparse replay failed");
        for (const auto& [loc, book] : r.final_books) {
            require(book.orders().size() == (loc == 1 ? 2u : 1u), "aliased locate");
            require(w.initial_books.at(loc).orders().empty(), "trial modified its checkpoint");
        }
    }
    w.jobs.back().worker = 1;
    try {
        (void)run_paced_replay(w, 8);
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::logic_error("nonadjacent split ownership accepted");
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

void check_rejected_start() {
    using Clock = ticktangle::MeasurementClock;
    const auto window = make_window(); // First ordinal is 2, selected in both modes.
    for (std::size_t stride : {1, 2}) {
        ReplayProfile profile;
        const auto before = Clock::now();
        const auto result = run_paced_replay(window, 4, 0, {stride, true, false}, &profile);
        const auto wall = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - before);
        require(!result.valid() && result.failure &&
                    result.failure->reason == PacedReplayFailureReason::timestamp_capacity &&
                    result.failure->job_index == 0 && result.published_jobs == 0 &&
                    result.attempted_jobs == 0 && result.attempts.empty(),
                "first rejected probe appeared to run");
        auto remaining = static_cast<std::uint64_t>(wall.count());
        for (auto ns : {profile.setup_ns, profile.lead_ns, profile.run_and_join_ns,
                        profile.collect_ns, profile.audit_ns}) {
            require(ns <= remaining, "early rejection wrapped a phase or exceeded wall time");
            remaining -= ns;
        }
        require(result.elapsed_ns <= profile.run_and_join_ns,
                "worker drain exceeded join on early rejection");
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

void check_probe_modes() {
    const auto source = make_window();
    for (bool paced : {false, true}) {
        for (bool empty : {false, true}) {
            for (std::size_t stride : {0, 1, 2, 100}) {
                const auto result = run_paced_replay(source, 8, 4, {stride, paced, empty});
                require(result.valid() && result.completed_jobs == 4, "loss in probe mode");
                require(result.final_books.at(1).orders().contains(2) == !empty,
                        "consumer state disagrees with mode");
                require(result.attempts.size() == (stride == 1 ? 4 : stride == 2 ? 2 : 0),
                        "wrong sample size");
                if (stride == 2) {
                    require(result.sampled_indexes == std::vector<std::size_t>{0, 2},
                            "sample depends on input index instead of source ordinal");
                }
                for (const auto& stamp : result.attempts) {
                    require(stamp.worker_finish_ns && (paced || !stamp.due_ns), "bad probe timing");
                }
            }
        }
    }
    const auto partial = run_paced_replay(source, 8, 1, {2, false, false});
    require(!partial.valid() && partial.failure->reason == PacedReplayFailureReason::timestamp_capacity &&
            partial.published_jobs == 2 && partial.attempts.size() == 1, "sample budget ignored");
    const auto off = run_paced_replay(source, 8, 0, {0, false, false});
    require(off.valid() && off.attempts.empty(), "disabled probes allocated rows");
}

void check_interleaved_probes() {
    InitializedReplayWindow w;
    w.backlog_at_measurement.resize(4); // Include an idle worker.
    w.first_measured_job = 0;
    for (std::uint16_t loc = 1; loc <= 3; ++loc) w.initial_books.try_emplace(loc, loc);
    for (std::size_t i = 0; i < 600; ++i) {
        const auto worker = (i % 7) % 3;
        w.jobs.push_back(add(3 * i + 1, i / 4, worker, static_cast<std::uint16_t>(worker + 1), i + 1));
    }
    for (const auto stride : {1u, 4u, 13u}) {
        std::vector<std::size_t> selected;
        for (std::size_t i = 0; i < w.jobs.size(); ++i) {
            if (w.jobs[i].ordinal % stride == 0) selected.push_back(i);
        }
        for (auto budget : {std::size_t{0}, selected.size() / 2, selected.size()}) {
            const auto run = run_paced_replay(w, 1024, budget, {stride, true, false});
            const bool complete = budget == selected.size();
            const auto published = complete ? w.jobs.size() : selected[budget];
            require(run.valid() == complete && run.attempts.size() == budget &&
                    run.completed_jobs == published && run.published_jobs == published,
                    "mixed-worker sampled prefix disagrees with timestamp budget");
            if (!complete) {
                require(run.failure && run.failure->reason == PacedReplayFailureReason::timestamp_capacity &&
                        run.failure->job_index == published, "wrong sampled cutoff");
            }
            std::array<std::uint64_t, 4> last{};
            for (std::size_t slot = 0; slot < budget; ++slot) {
                const auto index = selected[slot];
                const auto& job = w.jobs[index];
                const auto& row = run.attempts[slot];
                require((stride == 1 || run.sampled_indexes.at(slot) == index) &&
                        row.due_ns == job.due_offset_ns && row.worker_start_ns && row.worker_finish_ns &&
                        *row.worker_start_ns >= std::max(row.before_publish_ns, last[job.worker]) &&
                        *row.worker_finish_ns >= *row.worker_start_ns && *row.worker_finish_ns <= run.elapsed_ns,
                        "lost or misrouted worker timestamps");
                last[job.worker] = *row.worker_finish_ns;
            }
        }
    }
    // A duplicate add fails on worker 1. Only a sampled failure
    // must have a start without a finish. Preserve earlier samples.
    w.jobs[8].delta = w.jobs[1].delta; // ordinal 25, unsampled for stride 4
    for (const auto stride : {4u, 5u}) {
        const auto failed = run_paced_replay(w, 1024, 600, {stride, false, false});
        require(failed.failure && failed.failure->reason == PacedReplayFailureReason::worker_error &&
                failed.failure->job_index == 8, "failed job lost during probe collection");
        for (std::size_t k = 0; k < failed.sampled_indexes.size(); ++k) {
            const auto index = failed.sampled_indexes[k];
            const auto& stamp = failed.attempts[k];
            if (w.jobs[index].worker == 1) {
                require(stamp.worker_start_ns.has_value() == (index <= 8) &&
                        stamp.worker_finish_ns.has_value() == (index < 8),
                        "sampled worker failure fabricated or erased a completion");
            }
        }
    }
}

void check_probe_blocks() {
    using detail::ProbeBlock;
    using detail::ProbePlan;
    require(ProbeBlock::count(0) == 0 && ProbeBlock::count(64) == 1 && ProbeBlock::count(65) == 2,
            "incorrect block rounding");
    const std::array blocks{ProbeBlock{0, ~std::uint64_t{0}}, ProbeBlock{64, 0},
                            ProbeBlock{64, ProbeBlock::bit(128) | ProbeBlock::bit(191)}};
    const ProbePlan plan{{16, true, false}, blocks};
    for (std::size_t i = 0; i < 192; ++i) {
        const auto expected = i < 64 ? i : i == 128 ? 64 : i == 191 ? 65 : ProbePlan::skip;
        require(plan.slot(i) == expected && plan.selected(i) == (expected != ProbePlan::skip),
                "rank mismatch on dense, empty or final block");
    }
    auto window = make_window();
    window.jobs.clear();
    for (std::size_t i = 0; i < 193; ++i) {
        window.jobs.push_back(add(2*i+2, 0, i%2, static_cast<std::uint16_t>(1+i%2), i+100));
    }
    for (const std::size_t budget : {0, 63, 64, 65, 127, 192, 193}) {
        ReplayProfile profile;
        const auto r = run_paced_replay(window, 256, budget, {2, false, true}, &profile);
        require(r.valid() == (budget == 193) && r.expected_probes == 193 &&
                r.attempted_jobs == budget && r.completed_jobs == budget &&
                r.sampled_indexes.size() == budget && r.attempts.size() == budget &&
                profile.lookup_bytes == sizeof(ProbeBlock)*4 &&
                profile.worker_probe_bytes == budget*2*sizeof(std::uint64_t),
                "sampled budget mismatch across a block boundary");
    }
}

void check_timing_audit() {
    const std::array jobs{add(1, 0, 0, 1, 1), add(2, 10, 0, 1, 2)};
    const std::array<NativeDispatchTiming, 2> complete{{{0, 1, 2, 3, 4}, {10, 11, 12, 13, 14}}};
    require(!detail::audit_dispatch_timings(jobs, complete, 2), "complete timing rows failed audit");

    const detail::ProbePlan missing_plan{{2, true, false}, {}};
    require(detail::audit_dispatch_timings(jobs, {}, 2, 1, missing_plan).has_value(), "missing sample slots");
    SpscRing ring(2);
    const auto invalid = detail::dispatch_schedule(jobs, {}, [](auto) { return true; },
        [] { return 0; }, [&](auto) -> SpscRing& { return ring; }, missing_plan);
    require(invalid.failure && invalid.failure->reason == PacedReplayFailureReason::timestamp_capacity &&
            !invalid.published_jobs && !invalid.attempted_jobs, "incomplete plan attempted dispatch");
    const std::array skipped{detail::ProbeBlock{}};
    const detail::ProbePlan dropped_probe{{2, true, false}, skipped};
    require(detail::audit_dispatch_timings(jobs, {}, 2, 1, dropped_probe).has_value(), "missing scheduled sample");
    const auto invalid_stamp = [&](auto rows, std::size_t published) {
        const auto error = detail::audit_dispatch_timings(jobs, rows, published);
        require(error && error->reason == PacedReplayFailureReason::invalid_timestamp,
                "impossible producer history accepted");
    };
    invalid_stamp(complete, 1); // A failed push cannot have a consumer finish.
    invalid_stamp(complete, 3); // Only two jobs exist.
    auto wrong = complete;
    wrong[1].due_ns = 9;
    invalid_stamp(wrong, 2);
    wrong = complete;
    wrong[1].attempt_ns = 9;
    invalid_stamp(wrong, 2);
    wrong = complete;
    wrong[1].before_publish_ns = 10;
    invalid_stamp(wrong, 2);
    wrong = complete;
    wrong[0].before_publish_ns = 12;
    wrong[0].worker_start_ns = 12;
    wrong[0].worker_finish_ns = 13;
    invalid_stamp(wrong, 2);
    auto timings = complete;
    timings[0].worker_finish_ns = 14;
    require(detail::audit_dispatch_timings(jobs, timings, 2).has_value(), "overlap accepted");
    for (auto id : {std::size_t{63}, std::size_t{64}, std::numeric_limits<std::size_t>::max() - 1}) {
        auto sparse = jobs;
        sparse[0].worker = sparse[1].worker = id;
        require(detail::audit_dispatch_timings(sparse, timings, 2).has_value(), "sparse overlap accepted");
        sparse[1].worker = 0;
        require(!detail::audit_dispatch_timings(sparse, timings, 2), "independent workers conflated");
    }
    auto concurrent = jobs;
    concurrent[1].worker = 1;
    require(!detail::audit_dispatch_timings(concurrent, timings, 2, 2), "parallel work rejected");
    require(detail::audit_dispatch_timings(concurrent, timings, 2, 1).has_value(), "invalid owner");
    concurrent[1].ordinal = 1;
    require(detail::audit_dispatch_timings(concurrent, timings, 2, 2).has_value(), "duplicate ordinal");
    timings[0].worker_finish_ns = 13;
    require(!detail::audit_dispatch_timings(jobs, timings, 2), "adjacent work rejected");
    timings = complete;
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
#if defined(__APPLE__) && defined(__GLIBCXX__)
        const auto before = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
        const auto sample = static_cast<std::uint64_t>(
            ticktangle::MeasurementClock::now().time_since_epoch().count());
        const auto after = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
        require(before <= sample && sample <= after, "replay clock outside monotonic bracket");
#endif
        check_late_schedule();
        check_full_schedule();
        check_sparse_routing();
        check_live_pacing();
        check_live_burst_drain();
        check_timing_capacity();
        check_rejected_start();
        check_worker_failure();
        check_probe_blocks();
        check_timing_audit();
        check_probe_modes();
        check_interleaved_probes();
        check_rejected([](auto& w) { w.jobs.clear(); }, "empty replay accepted");
        check_rejected([](auto& w) { w.backlog_at_measurement.clear(); }, "no workers accepted");
        check_rejected([](auto& w) { w.first_measured_job = w.jobs.size(); }, "empty measurement accepted");
        check_rejected([](auto& w) { w.jobs[0].due_offset_ns = 1; }, "shifted origin accepted");
        check_rejected([](auto& w) { w.jobs[0].worker = 2; }, "out-of-range worker accepted");
        check_rejected([](auto& w) { w.initial_books.erase(2); }, "missing initial book accepted");
        check_rejected([](auto& w) { w.jobs.back().due_offset_ns = std::numeric_limits<std::int64_t>::max(); },
                       "clock origin plus offset overflow accepted");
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
