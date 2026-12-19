"""Freeze the Phase 7 CPU and stable-hash maps from validated development receipts."""

import argparse
from collections import Counter
from datetime import date
from pathlib import Path

from baselines import TYPES, VENUE, pack, _resolve_directory, stable_owner
from receipt import validate_receipt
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


def read_job_counts(path, *, identity=False):
    """Check a receipt and count supported jobs without allocating a bucket table."""
    meta = validate_receipt(path)
    counts = _development_counts(meta)
    fields = (counts, meta["archive_sha256"], meta["receipt_sha256"])
    return fields + (meta["semantic_sha256"],) if identity else fields


def _development_counts(meta):
    # The reader reconciles message types, full-session clocks, ordinals and directory identities.
    if (meta["cost_ns"], meta["workers"]) != (COST_NS, 2):
        raise ValueError("receipt settings differ from the frozen development configuration")
    if not meta["jobs"]:
        raise ValueError("receipt directory, message counts, or jobs do not reconcile")
    return meta["job_counts"]


def fit_market_baselines(receipts):
    if set(receipts) != set(DEVELOPMENT_DATES):
        raise ValueError("supply exactly the five frozen December 8–12, 2025 development dates")
    validated = {}
    for day in DEVELOPMENT_DATES:
        try:
            validated[day] = validate_receipt(receipts[day])
        except (OSError, ValueError, KeyError) as error:
            raise ValueError(f"{day}: {error}") from error
    return _fit_development(validated)


def _fit_development(receipts):
    """Fit only from strict reader results held in this process."""
    if set(receipts) != set(DEVELOPMENT_DATES):
        raise ValueError("supply exactly the five frozen December 8–12, 2025 development dates")

    counts = Counter()
    training = []
    archives = set()
    for day in DEVELOPMENT_DATES:
        try:
            meta = receipts[day]
            daily = _development_counts(meta)
            archive_sha256, receipt_sha256 = meta["archive_sha256"], meta["receipt_sha256"]
            semantic = meta["semantic_sha256"]
            if archive_sha256 in archives or semantic in archives:
                raise ValueError("duplicate development archive")
        except (OSError, ValueError, KeyError) as error:
            raise ValueError(f"{day}: {error}") from error
        archives.update((archive_sha256, semantic))
        counts.update(daily)
        training.append({"date": day.isoformat(), "archive_sha256": archive_sha256,
                         "receipt_sha256": receipt_sha256, "semantic_sha256": semantic})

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
    return _resolve_phase7(lock, expected_sha256, method, workers,
                           lambda: validate_receipt(receipt), evaluation_date)


def _resolve_phase7(lock, expected_sha256, method, workers, read_validated, evaluation_date):
    """Validate the lock before calling the strict reader or reusing a day-local result."""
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

    assignment = _resolve_directory(fit, method, read_validated, evaluation_date)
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
