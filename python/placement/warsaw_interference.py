"""Fit static Warsaw owners by exact training-week FIFO replay."""

import argparse
import json
from collections import Counter
from itertools import product
from pathlib import Path

import numpy as np

from lock_maps import digest, write_lock
from warsaw_held_out import fifo_waits, validate_training_lock
from warsaw_owner_maps import MODEL_COST_NS, WORKER_COUNTS
from warsaw_quote_misses import TIE_ORDERS, join_day, open_stocks, read_ledger, replay_costs, worker_queues


def partitions(symbols, workers):
    # Restricted growth strings eliminate equivalent worker permutations.
    for labels in product(range(workers), repeat=len(symbols)):
        if len(set(labels)) != workers:
            continue
        if all(owner <= 1 + max(labels[:i], default=-1) for i, owner in enumerate(labels)):
            yield tuple(tuple(s for s, owner in zip(symbols, labels) if owner == w) for w in range(workers))


def accumulate_day(inputs, totals):
    costs = replay_costs(True)
    isolated = {cost: {s: (row.arrivals + fifo_waits(row.arrivals, cost))[row.barriers] + cost
                       for s, row in inputs.items()} for cost in costs}
    for group, metrics in totals.items():
        if len(group) == 1:
            continue
        jobs = {s: inputs[s].arrivals for s in group}
        barriers = {s: inputs[s].barriers for s in group}
        for tie in TIE_ORDERS:
            queue, = worker_queues(jobs, barriers, dict.fromkeys(group, 0), 1, tie == TIE_ORDERS[1])
            for cost in costs:
                finish = queue.arrivals + fifo_waits(queue.arrivals, cost) + cost
                for s, positions in queue.positions.items():
                    shared, own, due = finish[positions], isolated[cost][s], inputs[s].deadlines
                    if np.any(shared < own):
                        raise ValueError("shared finish precedes isolation")
                    metrics["recoverable"] += int(np.count_nonzero((own < due) & (due <= shared)))
                    if cost == MODEL_COST_NS:
                        metrics["added_ns"] += int((shared - own).sum())


def choose(candidates, totals, counts):
    def objective(groups):
        return (sum(totals[g]["recoverable"] for g in groups),
                sum(totals[g]["added_ns"] for g in groups),
                max(sum(counts[s] for s in g) for g in groups), groups)

    groups = min(candidates, key=objective)
    misses, added, peak, _ = objective(groups)
    owners = {s: w for w, group in enumerate(groups) for s in group}
    return {"maps": {"interference": owners}, "owner_sha256": {"interference": digest(owners)},
            "partitions": len(candidates), "recoverable": misses, "added_ns": added, "peak_jobs": peak}


def fit(data, lock, pin, ledger):
    training = validate_training_lock(lock, pin)
    dates, sections, ledger_hash = read_ledger(ledger)
    if dates != training:
        raise ValueError("ledger must cover exactly the pinned Warsaw training dates")
    symbols = sorted(lock["stocks"])
    candidates = {str(w): list(partitions(symbols, w)) for w in WORKER_COUNTS if w <= len(symbols)}
    totals = {g: Counter() for choices in candidates.values() for groups in choices for g in groups}
    counts = Counter()
    with open_stocks(data) as stocks:
        for day in dates:
            daily = {s: sections[day, s] for s in symbols}
            inputs = join_day(stocks, day, daily)
            for s, row in inputs.items():
                if daily[s]["action"] != lock["stocks"][s]["sessions"][day.isoformat()]:
                    raise ValueError("training actions disagree with the pinned lock")
                counts[s] += row.arrivals.size
            accumulate_day(inputs, totals)
    if any(counts[s] != lock["features"][s]["count"] for s in symbols):
        raise ValueError("training jobs disagree with the pinned lock")
    fits = {w: choose(choices, totals, counts) for w, choices in candidates.items()}
    body = {"schema": 1, "scope": "warsaw_interference_fit", "venue": lock["venue"],
            "dataset_doi": lock["dataset_doi"], "baseline_lock_sha256": pin,
            "training_dates": lock["training_dates"], "training_ledger_sha256": ledger_hash,
            "costs_ns": list(replay_costs(True)), "delay_cost_ns": MODEL_COST_NS,
            "tie_orders": list(TIE_ORDERS), "fits": fits,
            "objective": ["recoverable", "added_ns", "peak_jobs", "sorted_groups"]}
    return {**body, "lock_sha256": digest(body)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "lock", "lock-pin", "ledger", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        lock = json.loads(args.lock.read_bytes())
        pin = args.lock_pin.read_text(encoding="ascii").strip()
        write_lock(args.output, fit(args.data, lock, pin, args.ledger), private=True)
    except (ImportError, OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
