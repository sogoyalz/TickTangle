"""Refit synthetic placement maps and lock them before evaluation."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

from baselines import METHODS, TYPES, VENUE, fit, resolve
from sensitivity import BUCKETS_NS, COMPARATORS, DEFAULT_BUCKET_NS, evaluate


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def unique_object(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate placement field")
    return obj


def refit(report_path, receipts, evaluation_dates, *, baselines_only=False, report_pin=None):
    report_bytes = report_path.read_bytes()
    if report_pin is not None and hashlib.sha256(report_bytes).hexdigest() != report_pin:
        raise ValueError("development report pin mismatch")
    report = json.loads(report_bytes, object_pairs_hook=unique_object)
    if (type(report["schema"]) is not int or report["schema"] not in (1, 2)
            or report["scope"] != "development_only"):
        raise ValueError("unsupported development report")
    if (any(type(report[k]) is not int for k in ("workers", "seed", "open_ns"))
            or not 1 <= report["workers"] <= 65535 or report["seed"] < 0
            or not 0 <= report["open_ns"] < 86400 * 10**9):
        raise ValueError("invalid development settings")
    shifts = report["shift_controls"]
    if not isinstance(shifts, list) or not 1 <= len(shifts) <= 999:
        raise ValueError("missing or invalid shift controls")
    bucket_ns = report["selected_bucket_ns"]
    comparator = report["comparator"]
    reference_ns = report["comparator_bucket_ns"]
    if bucket_ns not in BUCKETS_NS or comparator not in COMPARATORS or reference_ns != DEFAULT_BUCKET_NS:
        raise ValueError("unsupported frozen bucket or comparator")
    expected = {
        date.fromisoformat(row["date"]): (row["archive_sha256"], row["receipt_sha256"])
        for row in report["training"]
    }
    if len(expected) != len(report["training"]) or not expected or not report["development"]:
        raise ValueError("missing or duplicate training or development dates")
    if min(map(date.fromisoformat, report["development"])) <= max(expected):
        raise ValueError("development dates must follow training")
    training_dates = set(expected)
    for label, row in report["development"].items():
        day = date.fromisoformat(label)
        if day in expected:
            raise ValueError("overlapping training and development dates")
        expected[day] = row["archive_sha256"], row["receipt_sha256"]
    if not expected or set(receipts) != set(expected):
        raise ValueError("refit requires exactly the report's training and development dates")
    if not evaluation_dates or min(evaluation_dates) <= max(expected):
        raise ValueError("evaluation dates must follow every refit date")

    cost = report["cost_ns"]
    if type(cost) is not int or not 1 <= cost < 2**64:
        raise ValueError("invalid frozen service cost")
    options = (dict.fromkeys(TYPES, cost), report["workers"], report["seed"])
    baseline_fit = fit(receipts, *options, reference_ns, report["open_ns"])
    for source in baseline_fit["training"]:
        observed = (source["archive_sha256"], source["receipt_sha256"])
        day = date.fromisoformat(source["date"])
        if observed != expected[day]:
            raise ValueError(f"refit receipt does not match the development report for {day}")

    # Reproduce the entire development comparison from receipt jobs. Never use
    # the proposed winner as input to the independent FIFO scoring pass.
    training = {day: receipts[day] for day in training_dates}
    development = {day: (path, None) for day, path in receipts.items() if day not in training_dates}
    regenerated = evaluate(training, development, None, report["workers"], cost, report["seed"],
                           report["open_ns"], len(shifts), schema=report["schema"])
    if canonical(regenerated) != canonical(report):
        raise ValueError("development report does not match replayed comparisons")

    maps = {}
    for method in METHODS:
        owners = baseline_fit["maps"][method]
        maps[method] = {"owners": owners, "owner_sha256": digest(owners), "bucket_ns": reference_ns}
    if not baselines_only:
        candidate_fit = fit(receipts, *options, bucket_ns, report["open_ns"], include_co_burst=True)
        if candidate_fit["training"] != baseline_fit["training"]:
            raise ValueError("refit receipts changed while fitting the candidate")
        owners = candidate_fit["maps"]["co_burst"]
        maps["co_burst"] = {"owners": owners, "owner_sha256": digest(owners), "bucket_ns": bucket_ns}

    lock = {
        "schema": 1, "scope": "synthetic", "venue": VENUE,
        "report_sha256": hashlib.sha256(report_bytes).hexdigest(),
        "refit": baseline_fit["training"],
        "evaluation_dates": sorted(day.isoformat() for day in evaluation_dates),
        "workers": report["workers"], "seed": report["seed"], "open_ns": report["open_ns"],
        "cost_ns": cost, "selected_bucket_ns": bucket_ns, "comparator": comparator,
        "comparator_bucket_ns": reference_ns, "unseen_policy": "stable_hash_seed_venue_symbol",
        "maps": maps,
    }
    return {**lock, "lock_sha256": digest(lock)}


def resolve_locked(lock, method, receipt, evaluation_date):
    body = {key: value for key, value in lock.items() if key != "lock_sha256"}
    if lock["schema"] != 1 or lock["scope"] != "synthetic" or digest(body) != lock["lock_sha256"]:
        raise ValueError("invalid placement lock digest or schema")
    if evaluation_date.isoformat() not in lock["evaluation_dates"]:
        raise ValueError("date is outside the locked evaluation set")
    if method not in lock["maps"]:
        raise ValueError("requested map is outside the placement lock")
    entry = lock["maps"][method]
    if digest(entry["owners"]) != entry["owner_sha256"]:
        raise ValueError("invalid frozen owner map digest")
    resolved = resolve(
        {"schema": 1, "venue": lock["venue"], "workers": lock["workers"], "seed": lock["seed"],
         "training": lock["refit"], "maps": {method: entry["owners"]}},
        method, receipt, evaluation_date,
    )
    del resolved["fit_sha256"]
    result = {**resolved, "lock_sha256": lock["lock_sha256"], "owner_sha256": entry["owner_sha256"],
              "cost_ns": lock["cost_ns"]}
    return {**result, "resolved_sha256": digest(result)}


def write_lock(path, lock, *, private=False):
    # Publish a complete file atomically and fail if the destination exists.
    with tempfile.TemporaryDirectory(dir=path.parent) as temporary:
        staging = Path(temporary) / "lock.json"
        staging.write_bytes(canonical(lock) + b"\n")
        if private:
            staging.chmod(0o600)
        os.link(staging, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("report", type=Path)
    freeze.add_argument("--report-pin", help="independently retained SHA-256 of development report")
    freeze.add_argument("--receipt", nargs=2, action="append", required=True, metavar=("DATE", "PATH"))
    freeze.add_argument("--evaluation-date", type=date.fromisoformat, action="append", required=True)
    freeze.add_argument("--baselines-only", action="store_true")
    freeze.add_argument("--output", type=Path, required=True)
    apply = commands.add_parser("resolve")
    apply.add_argument("lock", type=Path)
    apply.add_argument("receipt", type=Path)
    apply.add_argument("--method", required=True)
    apply.add_argument("--date", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    try:
        if args.command == "freeze":
            receipts = {date.fromisoformat(day): Path(path) for day, path in args.receipt}
            evaluation_dates = set(args.evaluation_date)
            if len(receipts) != len(args.receipt) or len(evaluation_dates) != len(args.evaluation_date):
                raise ValueError("duplicate refit or evaluation date")
            write_lock(args.output, refit(args.report, receipts, evaluation_dates,
                                          baselines_only=args.baselines_only, report_pin=args.report_pin))
        else:
            resolved = resolve_locked(json.loads(args.lock.read_bytes(), object_pairs_hook=unique_object), args.method, args.receipt, args.date)
            sys.stdout.buffer.write(canonical(resolved) + b"\n")
    except (OSError, ValueError, KeyError, IndexError, TypeError, ImportError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
