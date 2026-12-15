"""Freeze the Phase 7 CPU and stable-hash maps from validated development receipts."""

import argparse
from collections import Counter
from datetime import date
from pathlib import Path

from baselines import TYPES, VENUE, pack, read_receipt, resolve, stable_owner
from lock_maps import digest, write_lock

DEVELOPMENT_DATES = tuple(date(2025, 12, day) for day in range(8, 13))
EVALUATION_DATES = tuple(date(2025, 12, day) for day in (16, 17, 18))
PROTOCOL_SHA256 = "734cb2f59e7a6b2c413c3f32c05dbc80265f23a39938537deecdddd3274aa6cb"
SEED = 1729
COST_NS = 300
BUCKET_NS = 100_000
OPEN_NS = 34_200_000_000_000
WORKER_COUNTS = (1, 2, 4)
TARGETS = ("AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "INTC", "CSCO", "QQQ", "SPY", "IBM")


def read_job_counts(path):
    """Check a receipt and count supported jobs without allocating a bucket table."""
    metadata = {}
    symbols = {}
    counts = Counter()
    job_types = Counter()
    message_types = {}
    last_ordinal = 0

    def consume(fields):
        nonlocal last_ordinal
        kind, *values = fields
        if kind in {"ticktangle_replay_receipt", "archive_sha256", "config", "totals"}:
            if kind in metadata:
                raise ValueError(f"duplicate receipt {kind} row")
            metadata[kind] = values
        elif kind == "owner":
            locate, _, padded = values
            symbol = padded.rstrip(" ")
            if locate in symbols or symbol in counts or not symbol or len(padded) != 8:
                raise ValueError("duplicate or invalid receipt directory entry")
            symbols[locate] = symbol
            counts[symbol] = 0
        elif kind == "message":
            message, count = values
            if message in message_types:
                raise ValueError("duplicate receipt message count")
            message_types[message] = int(count)
        elif kind == "job":
            ordinal, locate, message = values[:3]
            ordinal = int(ordinal)
            if ordinal <= last_ordinal or message not in TYPES or len(message) != 1:
                raise ValueError("invalid receipt job identity or source order")
            last_ordinal = ordinal
            counts[symbols[locate]] += 1
            job_types[message] += 1

    receipt_sha256 = read_receipt(path, consume)
    if metadata["ticktangle_replay_receipt"] not in (["5"], ["6"]):
        raise ValueError("expected replay receipt schema 5 or 6")
    cost, workers, _, clock, ties, scope = metadata["config"]
    if (cost, workers, clock, ties, scope) != (str(COST_NS), "2", "exchange_ns_reject_inversions",
                                              "ordinal_ties", "full_session"):
        raise ValueError("receipt settings differ from the frozen development configuration")

    archive_sha256, = metadata["archive_sha256"]
    if len(archive_sha256) != 64 or any(char not in "0123456789abcdef" for char in archive_sha256):
        raise ValueError("invalid input archive SHA-256")
    messages, instruments, jobs = map(int, metadata["totals"][:3])
    if (len(symbols) != instruments or sum(counts.values()) != jobs or jobs == 0 or
            sum(message_types.values()) != messages or last_ordinal > messages or
            any(job_types[message] != message_types.get(message, 0) for message in TYPES)):
        raise ValueError("receipt directory, message counts, or jobs do not reconcile")
    return counts, archive_sha256, receipt_sha256


def fit_market_baselines(receipts):
    if set(receipts) != set(DEVELOPMENT_DATES):
        raise ValueError("supply exactly the five frozen December 8–12, 2025 development dates")

    counts = Counter()
    training = []
    archives = set()
    for day in DEVELOPMENT_DATES:
        try:
            daily, archive_sha256, receipt_sha256 = read_job_counts(receipts[day])
            if archive_sha256 in archives:
                raise ValueError("duplicate development archive")
        except (OSError, ValueError, KeyError) as error:
            raise ValueError(f"{day}: {error}") from error
        archives.add(archive_sha256)
        counts.update(daily)
        training.append({"date": day.isoformat(), "archive_sha256": archive_sha256,
                         "receipt_sha256": receipt_sha256})

    features = {symbol: {"count": count, "work_ns": count * COST_NS} for symbol, count in counts.items()}
    top_100 = sorted(features, key=lambda symbol: (-features[symbol]["work_ns"], symbol))[:100]
    settings = {"schema": 1, "venue": VENUE, "training": training, "seed": SEED,
                "bucket_ns": BUCKET_NS, "open_ns": OPEN_NS, "costs_ns": dict.fromkeys(TYPES, COST_NS)}
    fits = {}
    for workers in WORKER_COUNTS:
        owners = {"cpu": pack(features, workers, "work_ns"),
                  "hash": {symbol: stable_owner(symbol, SEED, workers) for symbol in features}}
        if owners["cpu"] != pack(features, workers, "count"):
            raise ValueError("volume and CPU placement disagree at constant service cost")
        if workers == 1 and owners["cpu"] != owners["hash"]:
            raise ValueError("the one-worker controls disagree")
        fit = {**settings, "workers": workers, "maps": owners}
        fits[str(workers)] = {"fit": fit, "fit_sha256": digest(fit),
                              "owner_sha256": {method: digest(mapping) for method, mapping in owners.items()}}

    lock = {"schema": 1, "protocol_sha256": PROTOCOL_SHA256,
            "evaluation_dates": [day.isoformat() for day in EVALUATION_DATES],
            "primary_workers": 2, "fits": fits, "targets": list(TARGETS), "top_100": top_100}
    return {**lock, "lock_sha256": digest(lock)}


def resolve_market_lock(lock, expected_sha256, method, workers, receipt, evaluation_date):
    """Resolve a Phase 7 assignment against an independently recorded lock digest."""
    body = {key: value for key, value in lock.items() if key != "lock_sha256"}
    if (lock["schema"] != 1 or lock["protocol_sha256"] != PROTOCOL_SHA256 or
            lock["lock_sha256"] != expected_sha256 or digest(body) != expected_sha256):
        raise ValueError("invalid Phase 7 lock digest or protocol")
    if (lock["evaluation_dates"] != [day.isoformat() for day in EVALUATION_DATES] or
            evaluation_date not in EVALUATION_DATES):
        raise ValueError("date is outside the Phase 7 evaluation set")
    if workers not in WORKER_COUNTS or method not in {"cpu", "hash"}:
        raise ValueError("worker count or placement method is outside the Phase 7 lock")

    entry = lock["fits"][str(workers)]
    fit = entry["fit"]
    if (fit["workers"] != workers or fit["seed"] != SEED or fit["costs_ns"] != dict.fromkeys(TYPES, COST_NS) or
            [row["date"] for row in fit["training"]] != [day.isoformat() for day in DEVELOPMENT_DATES] or
            digest(fit) != entry["fit_sha256"]):
        raise ValueError("invalid frozen Phase 7 fit")
    owner_sha256 = entry["owner_sha256"][method]
    if digest(fit["maps"][method]) != owner_sha256:
        raise ValueError("invalid frozen Phase 7 owner map digest")

    assignment = resolve(fit, method, receipt, evaluation_date)
    resolved = {**assignment, "lock_sha256": expected_sha256,
                "owner_sha256": owner_sha256, "cost_ns": COST_NS}
    return {**resolved, "resolved_sha256": digest(resolved)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", nargs=2, action="append", required=True, metavar=("DATE", "PATH"))
    parser.add_argument("--output", required=True, type=Path, help="fresh path for the private lock")
    args = parser.parse_args()
    try:
        receipts = {date.fromisoformat(day): Path(path) for day, path in args.receipt}
        if len(receipts) != len(args.receipt):
            raise ValueError("duplicate development date")
        write_lock(args.output, fit_market_baselines(receipts))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
