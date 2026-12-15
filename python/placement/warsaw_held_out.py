"""Compare frozen Warsaw owner maps on later WSELOB-2017 sessions."""

import argparse
import json
from contextlib import ExitStack
from datetime import date
from pathlib import Path

from lock_maps import digest, write_lock
from warsaw_owner_maps import (DATASET_DOI, MODEL_COST_NS, ORDER_FILES, SEED, UPDATE_ACTIONS, VENUE,
                               WORKER_COUNTS, open_stock, read_stock_session)

METHODS = ("cpu", "hash")


def validate_lock(lock, pinned_sha256, dates):
    body = {key: value for key, value in lock.items() if key != "lock_sha256"}
    if lock["lock_sha256"] != pinned_sha256 or digest(body) != pinned_sha256:
        raise ValueError("Warsaw owner-map lock does not match the recorded digest")
    if (lock["schema"] != 1 or lock["scope"] != "warsaw_owner_map_fit" or lock["venue"] != VENUE or
            lock["dataset_doi"] != DATASET_DOI or lock["cost_ns"] != MODEL_COST_NS or lock["seed"] != SEED or
            lock["update_actions"] != list(UPDATE_ACTIONS)):
        raise ValueError("unsupported Warsaw owner-map lock")
    training = [date.fromisoformat(label) for label in lock["training_dates"]]
    if not training or sorted(set(training)) != training or any(day.year != 2017 for day in training):
        raise ValueError("invalid Warsaw training dates")
    if not dates or len(set(dates)) != len(dates) or any(day.year != 2017 or day <= training[-1] for day in dates):
        raise ValueError("evaluation requires distinct 2017 sessions after every training date")
    if set(lock["stocks"]) != set(ORDER_FILES) or any(
        lock["stocks"][symbol]["sha256"] != sha256 for symbol, (_, sha256) in ORDER_FILES.items()
    ):
        raise ValueError("Warsaw lock does not identify the expected order files")

    fits = lock["fits"]
    if set(fits) != {str(workers) for workers in WORKER_COUNTS}:
        raise ValueError("invalid worker counts in the Warsaw lock")
    for workers in WORKER_COUNTS:
        entry = fits[str(workers)]
        if set(entry["maps"]) != set(METHODS) or set(entry["owner_sha256"]) != set(METHODS):
            raise ValueError("invalid placement methods in the Warsaw lock")
        for method, owners in entry["maps"].items():
            if (set(owners) != set(ORDER_FILES) or digest(owners) != entry["owner_sha256"][method] or
                    any(type(owner) is not int or not 0 <= owner < workers for owner in owners.values())):
                raise ValueError("invalid owner map in the Warsaw lock")


def score(timestamps, owners, workers, cost_ns):
    import numpy as np

    groups = [[] for _ in range(workers)]
    for symbol, arrivals in timestamps.items():
        groups[owners[symbol]].append(arrivals)

    waiting = []
    for group in groups:
        if group:
            arrivals = np.concatenate(group)
            arrivals.sort()
            # Subtract each job's preceding service time to turn the FIFO
            # start recurrence into a running maximum.
            shifted = arrivals - np.arange(arrivals.size, dtype=np.int64) * cost_ns
            waiting.append(np.maximum.accumulate(shifted) - shifted)

    all_waiting = np.concatenate(waiting)
    p99_index = (99 * all_waiting.size + 99) // 100 - 1
    return {
        "jobs": all_waiting.size,
        "delayed_jobs": int(np.count_nonzero(all_waiting)),
        "total_wait_ns": int(all_waiting.sum()),
        "p99_wait_ns": int(np.partition(all_waiting, p99_index)[p99_index]),
        "max_wait_ns": int(all_waiting.max()),
        "peak_worker_work_ns": max(wait.size for wait in waiting) * cost_ns,
    }


def evaluate_session(stocks, day, fits, cost_ns):
    import numpy as np

    timestamps = {}
    for symbol, (archive, path, instrument) in stocks.items():
        chunks = []
        read_stock_session(archive, path, instrument, day, update_times=chunks)
        timestamps[symbol] = np.concatenate(chunks)

    comparisons = {}
    for workers in WORKER_COUNTS:
        maps = fits[str(workers)]["maps"]
        cpu = score(timestamps, maps["cpu"], workers, cost_ns)
        stable_hash = score(timestamps, maps["hash"], workers, cost_ns)
        if cpu["jobs"] != stable_hash["jobs"] or (workers == 1 and cpu != stable_hash):
            raise ValueError("Warsaw evaluation controls do not reconcile")
        comparisons[str(workers)] = {
            "cpu": cpu,
            "hash": stable_hash,
            "cpu_minus_hash": {key: value - stable_hash[key] for key, value in cpu.items() if key != "jobs"},
        }
    return comparisons


def evaluate(directory, lock, pinned_sha256, dates):
    dates = sorted(dates)
    validate_lock(lock, pinned_sha256, dates)
    with ExitStack() as stack:
        stocks = {}
        for symbol, (instrument, sha256) in ORDER_FILES.items():
            path = directory / f"{symbol}_lob_2017_zlib.h5"
            stocks[symbol] = (stack.enter_context(open_stock(path, sha256)), path, instrument)
        sessions = {day.isoformat(): evaluate_session(stocks, day, lock["fits"], lock["cost_ns"])
                    for day in dates}
    report = {"schema": 1, "scope": "warsaw_held_out_fifo", "venue": VENUE, "dataset_doi": DATASET_DOI,
              "owner_lock_sha256": pinned_sha256, "cost_ns": lock["cost_ns"], "sessions": sessions}
    return {**report, "report_sha256": digest(report)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--lock-pin", type=Path, required=True, help="private file of the pre-recorded lock digest")
    parser.add_argument("--evaluation-date", action="append", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, required=True, help="fresh private path under an ignored directory")
    args = parser.parse_args()
    try:
        lock = json.loads(args.lock.read_bytes())
        pin = args.lock_pin.read_text(encoding="ascii").strip()
        write_lock(args.output, evaluate(args.data, lock, pin, args.evaluation_date), private=True)
    except (ImportError, OSError, AttributeError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
