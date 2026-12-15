"""Trace each recoverable Warsaw quote miss back to its FIFO busy period."""

import argparse
import json
from bisect import bisect_right
from collections import Counter
from itertools import accumulate, combinations
from pathlib import Path

import numpy as np

from lock_maps import digest, write_lock
from warsaw_held_out import METHODS, fifo_waits, validate_lock
from warsaw_owner_maps import DATASET_DOI, MODEL_COST_NS, VENUE, WORKER_COUNTS
from warsaw_quote_misses import TIE_ORDERS, replay_costs, join_day, open_stocks, read_ledger, worker_queues


def replay_barrier(begin, preceding, arrival, cost, removed):
    ready = begin
    for job in preceding:
        if job["symbol"] not in removed:
            ready = max(ready, job["arrival_ns"]) + cost
    return max(ready, arrival) + cost


def removal_effects(begin, preceding, symbol, arrival, cost, finish, isolated, deadline):
    rivals = sorted({job["symbol"] for job in preceding} - {symbol})
    if (replay_barrier(begin, preceding, arrival, cost, ()) != finish or
            replay_barrier(begin, preceding, arrival, cost, rivals) != isolated):
        raise ValueError("Warsaw busy period does not reproduce the shared and isolated finishes")

    removals = {}
    minimal = []
    for size in range(1, len(rivals) + 1):
        for candidate in combinations(rivals, size):
            removed = frozenset(candidate)
            if any(known <= removed for known in minimal):
                continue
            counterfactual = replay_barrier(begin, preceding, arrival, cost, removed)
            if not isolated <= counterfactual <= finish:
                raise ValueError("Warsaw rival removal falls outside the shared and isolated finishes")
            if counterfactual < deadline:
                minimal.append(removed)
            if size == 1:
                removals[candidate[0]] = {
                    "finish_ns": counterfactual, "advance_ns": finish - counterfactual,
                    "rescued": counterfactual < deadline,
                }
    if not minimal:
        raise ValueError("Warsaw recoverable miss has no rescuing rival set")
    return removals, [sorted(group) for group in minimal]


def trace_queue(queue, inputs, sections, isolated, cost):
    arrivals = queue.arrivals
    waiting = fifo_waits(arrivals, cost)
    starts = arrivals + waiting
    finishes = starts + cost
    busy_starts = np.flatnonzero(waiting == 0)
    ends = list(accumulate(inputs[symbol].arrivals.size for symbol in queue.symbols))
    traces = []

    def identify(index):
        source = int(queue.source_order[index])
        group = bisect_right(ends, source)
        symbol = queue.symbols[group]
        local = source - (ends[group - 1] if group else 0)
        return symbol, int(inputs[symbol].source_rows[local]), inputs[symbol].actions[local].decode("ascii")

    for symbol, positions in queue.positions.items():
        deadline = inputs[symbol].deadlines
        own = isolated[symbol]
        if np.any(finishes[positions] < own):
            raise ValueError("shared Warsaw finish precedes isolation")
        misses = np.flatnonzero((finishes[positions] >= deadline) & (own < deadline))
        labels = sections[symbol]["labels"]
        eligible = labels[labels[:, 2] != 0]
        for label in misses:
            index = int(positions[label])
            begin_index = int(busy_starts[np.searchsorted(busy_starts, index, side="right") - 1])
            begin = int(starts[begin_index])
            arrival, start, finish = int(arrivals[index]), int(starts[index]), int(finishes[index])
            own_finish, due = int(own[label]), int(deadline[label])
            target, ordinal, action = identify(index)
            barrier, barrier_time, successor, successor_time = map(int, eligible[label])
            if (target, ordinal, arrival, due) != (symbol, barrier, barrier_time, successor_time):
                raise ValueError("Warsaw busy period barrier does not match the quote ledger")
            preceding = []
            for earlier in range(begin_index, index):
                stock, source_row, event = identify(earlier)
                service_start, service_end = int(starts[earlier]), int(finishes[earlier])
                if service_end <= arrival:
                    role = "completed_before_arrival"
                elif service_start < arrival:
                    role = "in_service"
                else:
                    role = "queued_ahead"
                preceding.append({
                    "symbol": stock, "source_row": source_row, "action": event, "arrival_ns": int(arrivals[earlier]),
                    "start_ns": service_start, "finish_ns": service_end, "role_at_barrier": role,
                    "remaining_ns": max(0, service_end - max(arrival, service_start)),
                })
            if sum(job["remaining_ns"] for job in preceding) != start - arrival:
                raise ValueError("Warsaw busy period does not account for the barrier's queue wait")
            removals, minimal = removal_effects(begin, preceding, symbol, arrival, cost, finish, own_finish, due)
            traces.append({
                "symbol": symbol, "barrier_row": ordinal, "barrier_action": action, "successor_row": successor,
                "worker": queue.worker, "busy_begin_ns": begin, "arrival_ns": arrival, "start_ns": start,
                "deadline_ns": due, "finish_ns": finish, "isolated_finish_ns": own_finish,
                "added_delay_ns": finish - own_finish, "preceding": preceding,
                "remove_each_rival": removals, "minimal_rescuing_sets": minimal,
            })
    return traces


def verify_score_report(report, pin, ledger_sha256, dates, stress=False):
    costs = replay_costs(stress)
    body = {key: value for key, value in report.items() if key != "report_sha256"}
    if report["report_sha256"] != digest(body):
        raise ValueError("invalid Warsaw quote miss report digest")
    expected = {"schema": 1, "scope": "warsaw_quote_lifetime_misses" + ("_stress" if stress else ""), "venue": VENUE, "dataset_doi": DATASET_DOI,
                "owner_lock_sha256": pin, "quote_ledger_sha256": ledger_sha256, "costs_ns": list(costs),
                "primary_cost_ns": MODEL_COST_NS, "primary_workers": 2, "primary_tie_order": TIE_ORDERS[0]}
    if (any(report[key] != value for key, value in expected.items()) or
            set(report["sessions"]) != {day.isoformat() for day in dates}):
        raise ValueError("Warsaw quote miss report does not match the frozen replay")


def trace_day(inputs, sections, fits, expected, costs):
    jobs = {symbol: rows.arrivals for symbol, rows in inputs.items()}
    barriers = {symbol: rows.barriers for symbol, rows in inputs.items()}
    if expected["jobs"] != sum(arrivals.size for arrivals in jobs.values()):
        raise ValueError("Warsaw trace source job count differs from the quote miss report")
    isolated = {
        cost: {symbol: (times + fifo_waits(times, cost))[barriers[symbol]] + cost for symbol, times in jobs.items()}
        for cost in costs
    }
    report = {tie: {str(cost): {} for cost in costs} for tie in TIE_ORDERS}
    for tie in TIE_ORDERS:
        for workers in map(str, WORKER_COUNTS):
            owners = fits[workers]["maps"]
            queues = {method: worker_queues(jobs, barriers, owners[method], int(workers), tie == TIE_ORDERS[1])
                      for method in METHODS}
            for cost, own in isolated.items():
                previous = expected["comparisons"][tie][str(cost)][workers]
                methods = {}
                for method, group in queues.items():
                    traces = [trace for queue in group for trace in trace_queue(queue, inputs, sections, own, cost)]
                    counts = Counter(trace["symbol"] for trace in traces)
                    field = method + "_isolation_recoverable"
                    if (len(traces) != previous["total"][field] or set(previous["symbols"]) != set(jobs) or
                            any(counts[symbol] != previous["symbols"][symbol][field] for symbol in jobs)):
                        raise ValueError(f"Warsaw traces disagree with the quote miss report for {tie}, {cost} ns, "
                                         f"{workers} workers, {method}")
                    methods[method] = sorted(traces, key=lambda row: (row["symbol"], row["barrier_row"]))
                report[tie][str(cost)][workers] = methods
    return report


def summarize(traces):
    rival_effects = {}
    single_rescues = 0
    for trace in traces:
        single_rescues += any(len(group) == 1 for group in trace["minimal_rescuing_sets"])
        for rival, outcome in trace["remove_each_rival"].items():
            counts = rival_effects.setdefault(rival, Counter(appeared=0, advanced=0, rescued=0))
            counts["appeared"] += 1
            counts["advanced"] += outcome["advance_ns"] > 0
            counts["rescued"] += outcome["rescued"]
    return {"recoverable_misses": len(traces), "single_rival_rescuable": single_rescues,
            "joint_removal_required": len(traces) - single_rescues, "rivals": rival_effects}


def evaluate(data, lock, pin, ledger, score_report, *, stress=False):
    costs = replay_costs(stress)
    dates, sections, ledger_sha256 = read_ledger(ledger)
    validate_lock(lock, pin, dates)
    verify_score_report(score_report, pin, ledger_sha256, dates, stress)
    sessions = {}
    with open_stocks(data) as stocks:
        for day in dates:
            label = day.isoformat()
            daily = {symbol: sections[day, symbol] for symbol in stocks}
            inputs = join_day(stocks, day, daily, include_actions=True)
            try:
                sessions[label] = trace_day(inputs, daily, lock["fits"], score_report["sessions"][label], costs)
            except ValueError as error:
                raise ValueError(f"{day}: {error}") from error
    pooled = {}
    for tie in TIE_ORDERS:
        pooled[tie] = {}
        for cost in map(str, costs):
            pooled[tie][cost] = {}
            for workers in map(str, WORKER_COUNTS):
                methods = {}
                for method in METHODS:
                    traces = [row for session in sessions.values() for row in session[tie][cost][workers][method]]
                    summary = summarize(traces)
                    if summary["recoverable_misses"] != score_report["pooled"][tie][cost][workers]["total"][
                        method + "_isolation_recoverable"
                    ]:
                        raise ValueError("pooled Warsaw trace counts differ from the quote miss report")
                    methods[method] = summary
                pooled[tie][cost][workers] = methods
    report = {"schema": 1, "scope": "warsaw_recoverable_miss_traces" + ("_stress" if stress else ""), "venue": VENUE, "dataset_doi": DATASET_DOI,
              "owner_lock_sha256": pin, "quote_ledger_sha256": ledger_sha256,
              "score_report_sha256": score_report["report_sha256"], "primary_cost_ns": MODEL_COST_NS,
              "primary_workers": 2, "primary_tie_order": TIE_ORDERS[0], "costs_ns": list(costs),
              "sessions": sessions, "pooled": pooled}
    return {**report, "report_sha256": digest(report)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--lock-pin", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--score-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="fresh private path under an ignored directory")
    parser.add_argument("--stress", action="store_true", help="use the extended service-cost sweep")
    parser.add_argument("--causes", action="store_true", help="explain individual rival jobs in stress mode")
    args = parser.parse_args()
    if args.causes and not args.stress:
        parser.error("--causes requires --stress")
    try:
        lock = json.loads(args.lock.read_bytes())
        pin = args.lock_pin.read_text(encoding="ascii").strip()
        score_report = json.loads(args.score_report.read_bytes())
        report = evaluate(args.data, lock, pin, args.ledger, score_report, stress=args.stress)
        if args.causes:
            from warsaw_stress_causes import analyze
            report = analyze(report)
        write_lock(args.output, report, private=True)
    except (ImportError, OSError, AttributeError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
