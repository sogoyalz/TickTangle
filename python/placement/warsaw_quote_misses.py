"""Score private Warsaw quote lifetimes against frozen placement maps."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from baselines import read_receipt
from lock_maps import digest, write_lock
from warsaw_held_out import COST_GRID_NS, METHODS, STRESS_COSTS_NS, fifo_waits, validate_lock
from warsaw_owner_maps import DATASET_DOI, MODEL_COST_NS, ORDER_FILES, RESET, UPDATE_ACTIONS, VENUE, WORKER_COUNTS
from warsaw_owner_maps import open_stock, read_stock_session
from warsaw_quote_replay import WINDOW_END, WINDOW_START, window_ns

TIE_ORDERS = ("symbol_ascending", "symbol_descending")
CENSOR_REASONS = {"book_reset", "locked_or_crossed", "missing_side", "window_end", "zero_price"}
LEDGER_HEADER = (["ticktangle_warsaw_quote_ledger", "1"], ["dataset_doi", DATASET_DOI],
                 ["venue", VENUE], ["price_ticks_per_pln", "10000"])


@dataclass
class SessionJobs:
    arrivals: np.ndarray
    barriers: np.ndarray
    deadlines: np.ndarray
    source_rows: np.ndarray
    actions: np.ndarray | None


@dataclass
class WorkerQueue:
    arrivals: np.ndarray
    positions: dict
    worker: int
    symbols: list
    source_order: np.ndarray


def read_ledger(path):
    headers = iter(LEDGER_HEADER)
    sessions = {}
    key = None
    block = None

    def number(token):
        if not token.isdecimal() or len(token)>19 or (token[0]=="0" and len(token)>1) or int(token)>=2**63:
            raise ValueError("invalid Warsaw ledger integer")
        return int(token)

    def consume(fields):
        nonlocal key, block
        expected = next(headers, None)
        if expected is not None:
            if fields != expected:
                raise ValueError("unsupported Warsaw quote ledger header")
            return
        kind, *values = fields
        if kind == "session":
            if block is not None:
                raise ValueError("quote ledger section has no totals")
            label, symbol, sha256, start, end = values
            day = date.fromisoformat(label)
            window = (window_ns(day, WINDOW_START), window_ns(day, WINDOW_END))
            key = (day, symbol)
            if (day.isoformat()!=label or day.year!=2017 or key in sessions or symbol not in ORDER_FILES or sha256 != ORDER_FILES[symbol][1] or
                    (number(start), number(end)) != window):
                raise ValueError("duplicate or incompatible quote ledger section")
            block = {"window": window, "action": {}, "exclusion": {}, "labels": [], "censored": Counter()}
            return
        if block is None:
            raise ValueError("quote ledger row outside a session")
        if kind in ("action", "exclusion"):
            name, amount = values
            count = number(amount)
            allowed = (*UPDATE_ACTIONS, RESET) if kind == "action" else CENSOR_REASONS
            if name not in allowed or name in block[kind] or count <= 0:
                raise ValueError("invalid quote ledger action or exclusion")
            block[kind][name] = count
        elif kind == "version":
            ordinal, time, bid, ask = map(number, values[:4])
            next_ordinal, next_time, lifetime, reason = values[4:]
            start, end = block["window"]
            previous = block["labels"][-1] if block["labels"] else (0, 0, 0, 0)
            if (not 0 < bid < ask <= 2**32 - 1 or not start <= time < end or
                    ordinal <= previous[0] or time <= previous[1] or
                    block["censored"]["window_end"] or
                    (previous[2] and ((ordinal, time) != previous[2:] or (bid,ask)==block["last_pair"]))):
                raise ValueError("invalid quote ledger barrier")
            block["last_pair"] = (bid,ask)
            if reason == "-":
                successor, deadline, duration = number(next_ordinal), number(next_time), number(lifetime)
                if not (successor > ordinal and time < deadline < end and duration == deadline - time):
                    raise ValueError("invalid quote ledger successor")
            else:
                if reason not in CENSOR_REASONS or (next_ordinal, next_time, lifetime) != ("-", "-", "-"):
                    raise ValueError("invalid quote ledger censor")
                block["censored"][reason] += 1
                successor = deadline = 0
            block["labels"].append((ordinal, time, successor, deadline))
        elif kind == "totals":
            sources, window_jobs, eligible, censored = map(number, values)
            labels = block["labels"]
            resets = block["action"].get(RESET,0)
            excluded = block["exclusion"]
            invalid_updates = sum(excluded.get(k,0) for k in ("missing_side","locked_or_crossed","zero_price"))
            if (sources != sum(block["action"].values()) or not resets or not 0 < window_jobs <= sources-resets or
                    excluded.get("window_end")!=1 or excluded.get("book_reset",0)>resets or
                    invalid_updates + len(labels) + int(bool(labels)) > window_jobs or
                    censored != sum(block["censored"].values()) or eligible != len(labels) - censored or
                    (labels and (labels[-1][0] > sources or labels[-1][2])) or
                    any(count > block["exclusion"].get(reason, 0) for reason, count in block["censored"].items())):
                raise ValueError("quote ledger totals do not reconcile")
            block.pop("last_pair",None)
            block["labels"] = np.asarray(labels, dtype=np.int64).reshape(-1, 4)
            block["window_jobs"] = window_jobs
            sessions[key] = block
            block = None
        else:
            raise ValueError("unsupported Warsaw quote ledger row")

    sha256 = read_receipt(path, consume, digest_field="ledger_sha256")
    dates = sorted({day for day, _ in sessions})
    if not dates or block is not None or set(sessions) != {(day, symbol) for day in dates for symbol in ORDER_FILES}:
        raise ValueError("Warsaw quote ledger must cover every stock on each replay date")
    return dates, sessions, sha256


def join_jobs(archive, path, instrument, day, section, *, include_actions=False):
    times = []
    ordinals = []
    action_chunks = []
    previous_rows = 0

    def collect(rows):
        nonlocal previous_rows
        supported = rows["action_type"] != RESET.encode("ascii")
        times.append(rows["time"][supported].astype(np.int64, copy=False))
        ordinals.append(np.flatnonzero(supported) + previous_rows + 1)
        if include_actions:
            action_chunks.append(rows["action_type"][supported])
        previous_rows += len(rows)

    action_counts = read_stock_session(archive, path, instrument, day, consume_rows=collect)
    arrivals, source_rows = np.concatenate(times), np.concatenate(ordinals)
    start, end = section["window"]
    window_jobs = np.searchsorted(arrivals, end) - np.searchsorted(arrivals, start)
    if action_counts != section["action"] or window_jobs != section["window_jobs"]:
        raise ValueError("quote ledger and archive job counts disagree")

    def find(rows, timestamps):
        index = np.searchsorted(source_rows, rows)
        if (np.any(index >= arrivals.size) or np.any(source_rows[index] != rows) or
                np.any(arrivals[index] != timestamps) or
                np.any(index != np.searchsorted(arrivals, timestamps, side="right") - 1)):
            raise ValueError("quote ledger label does not match a final tied archive job")
        return index

    barrier, time, successor, deadline = section["labels"].T
    eligible = successor != 0
    barriers = find(barrier, time)[eligible]
    find(successor[eligible], deadline[eligible])
    actions = np.concatenate(action_chunks) if include_actions else None
    return SessionJobs(arrivals, barriers, deadline[eligible], source_rows, actions)


def worker_queues(jobs, barriers, owners, workers, reverse):
    queues = []
    ordered_symbols = sorted(jobs, reverse=reverse)
    for worker in range(workers):
        symbols = [symbol for symbol in ordered_symbols if owners[symbol] == worker]
        if not symbols:
            continue
        arrivals = np.concatenate([jobs[symbol] for symbol in symbols])
        order = np.argsort(arrivals, kind="stable")
        ranks = np.empty_like(order)
        ranks[order] = np.arange(order.size)
        positions = {}
        offset = 0
        for symbol in symbols:
            positions[symbol] = ranks[offset + barriers[symbol]]
            offset += jobs[symbol].size
        queues.append(WorkerQueue(arrivals[order], positions, worker, symbols, order))
    return queues


def shared_finishes(queues, cost):
    finishes = {}
    for queue in queues:
        waiting = fifo_waits(queue.arrivals, cost)
        for symbol, index in queue.positions.items():
            finishes[symbol] = queue.arrivals[index] + waiting[index] + cost
    return finishes


def classify(deadline, isolated, cpu, stable_hash, censored):
    if np.any(isolated > cpu) or np.any(isolated > stable_hash):
        raise ValueError("shared Warsaw finish precedes isolation")
    intrinsic = isolated >= deadline
    cpu_expired = cpu >= deadline
    hash_expired = stable_hash >= deadline
    cpu_recoverable = cpu_expired & ~intrinsic
    hash_recoverable = hash_expired & ~intrinsic
    return Counter(eligible=deadline.size, censored=censored, intrinsic=int(np.count_nonzero(intrinsic)),
                   cpu_expired=int(np.count_nonzero(cpu_expired)), hash_expired=int(np.count_nonzero(hash_expired)),
                   cpu_isolation_recoverable=int(np.count_nonzero(cpu_recoverable)),
                   hash_isolation_recoverable=int(np.count_nonzero(hash_recoverable)),
                   rescues=int(np.count_nonzero(hash_recoverable & ~cpu_recoverable)),
                   new_harms=int(np.count_nonzero(cpu_recoverable & ~hash_recoverable)))


def with_rates(counts):
    eligible = counts["eligible"]
    return {**counts, "cpu_on_time": eligible - counts["cpu_expired"],
            "hash_on_time": eligible - counts["hash_expired"],
            "cpu_isolation_recoverable_per_10000":
                10_000 * counts["cpu_isolation_recoverable"] / eligible if eligible else None,
            "hash_isolation_recoverable_per_10000":
                10_000 * counts["hash_isolation_recoverable"] / eligible if eligible else None,
            "paired_improvement_per_10000":
                10_000 * (counts["rescues"] - counts["new_harms"]) / eligible if eligible else None}


EXTENDED_COSTS_NS = tuple(1_000 * 2**power for power in range(1, 11))


def replay_costs(stress):
    if stress:
        return (MODEL_COST_NS, 1_000, *EXTENDED_COSTS_NS)
    return COST_GRID_NS


def score_session(jobs, barriers, deadlines, sections, fits, pooled, costs):
    isolated = {
        cost: {symbol: (times + fifo_waits(times, cost))[barriers[symbol]] + cost for symbol, times in jobs.items()}
        for cost in costs
    }
    report = {}
    for tie in TIE_ORDERS:
        results = {str(cost): {} for cost in costs}
        for workers in WORKER_COUNTS:
            owners = fits[str(workers)]["maps"]
            queues = {method: worker_queues(jobs, barriers, owners[method], workers, tie == TIE_ORDERS[1])
                      for method in METHODS}
            for cost in costs:
                cpu = shared_finishes(queues["cpu"], cost)
                stable_hash = shared_finishes(queues["hash"], cost)
                total = Counter()
                symbols = {}
                for symbol, deadline in deadlines.items():
                    if workers == 1 and np.any(cpu[symbol] != stable_hash[symbol]):
                        raise ValueError("one-worker Warsaw controls disagree")
                    counts = classify(deadline, isolated[cost][symbol], cpu[symbol], stable_hash[symbol],
                                      sum(sections[symbol]["censored"].values()))
                    # Counter addition drops zero keys. Update preserves them.
                    total.update(counts)
                    pooled[tie, str(cost), str(workers), symbol].update(counts)
                    symbols[symbol] = with_rates(counts)
                results[str(cost)][str(workers)] = {"total": with_rates(total), "symbols": symbols}
        report[tie] = results
    return report


@contextmanager
def open_stocks(data):
    with ExitStack() as stack:
        stocks = {}
        for symbol, (instrument, sha256) in ORDER_FILES.items():
            path = data / f"{symbol}_lob_2017_zlib.h5"
            stocks[symbol] = (stack.enter_context(open_stock(path, sha256)), path, instrument)
        yield stocks


def join_day(stocks, day, sections, *, include_actions=False):
    jobs = {}
    for symbol, (archive, path, instrument) in stocks.items():
        try:
            jobs[symbol] = join_jobs(archive, path, instrument, day, sections[symbol], include_actions=include_actions)
        except ValueError as error:
            raise ValueError(f"{day}, {symbol}: {error}") from error
    return jobs


def evaluate(data, lock, pin, ledger, *, stress=False):
    costs = replay_costs(stress)
    dates, sections, ledger_sha256 = read_ledger(ledger)
    validate_lock(lock, pin, dates)
    sessions = {}
    pooled = {(tie, str(cost), str(workers), symbol): Counter()
              for tie in TIE_ORDERS for cost in costs for workers in WORKER_COUNTS for symbol in ORDER_FILES}
    with open_stocks(data) as stocks:
        for day in dates:
            daily = {symbol: sections[day, symbol] for symbol in stocks}
            inputs = join_day(stocks, day, daily)
            jobs = {symbol: rows.arrivals for symbol, rows in inputs.items()}
            barriers = {symbol: rows.barriers for symbol, rows in inputs.items()}
            deadlines = {symbol: rows.deadlines for symbol, rows in inputs.items()}
            sessions[day.isoformat()] = {
                "jobs": sum(times.size for times in jobs.values()),
                "censor_reasons": {symbol: section["censored"] for symbol, section in daily.items()},
                "comparisons": score_session(jobs, barriers, deadlines, daily, lock["fits"], pooled, costs),
            }
    pooled_report = {}
    for tie in TIE_ORDERS:
        pooled_report[tie] = {}
        for cost in map(str, costs):
            pooled_report[tie][cost] = {}
            for workers in map(str, WORKER_COUNTS):
                counts = {symbol: pooled[tie, cost, workers, symbol] for symbol in ORDER_FILES}
                total = Counter()
                for symbol_counts in counts.values():
                    total.update(symbol_counts)
                pooled_report[tie][cost][workers] = {
                    "total": with_rates(total), "symbols": {symbol: with_rates(row) for symbol, row in counts.items()}
                }

    report = {"schema": 1, "scope": "warsaw_quote_lifetime_misses" + ("_stress" if stress else ""), "venue": VENUE, "dataset_doi": DATASET_DOI,
              "owner_lock_sha256": pin, "quote_ledger_sha256": ledger_sha256, "primary_cost_ns": MODEL_COST_NS,
              "primary_workers": 2, "primary_tie_order": TIE_ORDERS[0], "costs_ns": list(costs),
              "stress_costs_ns": list(EXTENDED_COSTS_NS if stress else STRESS_COSTS_NS), "sessions": sessions, "pooled": pooled_report}
    return {**report, "report_sha256": digest(report)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--lock-pin", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="fresh private path under an ignored directory")
    parser.add_argument("--stress", action="store_true", help="use the extended service-cost sweep")
    args = parser.parse_args()
    try:
        lock = json.loads(args.lock.read_bytes())
        pin = args.lock_pin.read_text(encoding="ascii").strip()
        write_lock(args.output, evaluate(args.data, lock, pin, args.ledger, stress=args.stress), private=True)
    except (ImportError, OSError, AttributeError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
