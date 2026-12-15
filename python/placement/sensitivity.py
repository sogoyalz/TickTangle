"""Evaluate co-burst bucket settings and shifted-training controls on development data."""

import argparse
import hashlib
import json
import random
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from baselines import TYPES, collect_training, fit, read_receipt, resolve
from co_burst import place_co_burst

FIVE_MIN_NS = 300_000_000_000
BUCKETS_NS = (10_000, 100_000, 1_000_000)
DEFAULT_BUCKET_NS = 100_000
COMPARATORS = ("cpu", "volume", "peak")
RUNNER = Path(__file__).resolve().parents[1] / "analysis" / "replay_receipt.py"


def shifted_demand(demand, bucket_ns, seed):
    if bucket_ns <= 0 or FIVE_MIN_NS % bucket_ns:
        raise ValueError("bucket size must divide a five-minute block")
    block_size = FIVE_MIN_NS // bucket_ns
    rng = random.Random(seed)
    shifted = {}
    for symbol, buckets in sorted(demand.items()):
        groups = defaultdict(list)
        for (day, bucket), work in buckets.items():
            block, position = divmod(bucket, block_size)
            groups[day, block].append((position, work))
        shifted[symbol] = {}
        for (day, block), entries in sorted(groups.items()):
            rotation = rng.randrange(block_size)
            for position, work in entries:
                bucket = block * block_size + (position + rotation) % block_size
                shifted[symbol][day, bucket] = work
    return shifted


def receipt_summary(path, expected_cost, expected_workers):
    population = hashlib.sha256()
    totals = archive_hash = config = None

    def consume(fields):
        nonlocal totals, archive_hash, config
        if fields[0] == "archive_sha256":
            archive_hash = fields[1]
        elif fields[0] == "config":
            config = tuple(map(int, fields[1:3]))
        elif fields[0] == "totals":
            totals = tuple(map(int, fields[1:9]))
        elif fields[0] == "version":
            population.update(("\t".join(fields) + "\n").encode("ascii"))
        elif fields[0] == "job":
            # Source identity, arrival, and the two isolated clock columns.
            parts = fields[1:4] + fields[5:6] + fields[8:10]
            population.update(("\t".join(parts) + "\n").encode("ascii"))

    receipt_hash = read_receipt(path, consume)
    if totals is None or archive_hash is None or config != (expected_cost, expected_workers):
        raise ValueError("development receipt has missing inventory or different replay settings")
    _, _, jobs, eligible, expired, censored, intrinsic, recoverable = totals
    if eligible == 0:
        raise ValueError("development replay has no eligible quotes")
    if expired != intrinsic + recoverable or expired > eligible:
        raise ValueError("development receipt outcome counts do not reconcile")
    return {
        "archive_sha256": archive_hash, "receipt_sha256": receipt_hash,
        "population_sha256": population.hexdigest(), "jobs": jobs, "eligible": eligible,
        "censored": censored, "intrinsic": intrinsic, "recoverable": recoverable,
    }


class DevelopmentReplay:
    def __init__(self, executable, development, workers, cost_ns, directory):
        self.executable = executable
        self.development = development
        self.workers = workers
        self.cost_ns = cost_ns
        self.directory = directory
        self.cache = {}
        self.reference = {day: receipt_summary(receipt, cost_ns, workers)
                          for day, (receipt, _) in development.items()}
        if len({row["archive_sha256"] for row in self.reference.values()}) != len(development):
            raise ValueError("duplicate development archive")

    def evaluate(self, artifact, method):
        daily = {}
        for day, (receipt, archive) in sorted(self.development.items()):
            resolved = resolve(artifact, method, receipt, day)
            key = (day, tuple(sorted(resolved["owners"].items())))
            if key not in self.cache:
                map_path = self.directory / "owners.json"
                result_path = self.directory / "mapped.tsv"
                map_path.write_text(json.dumps(resolved, sort_keys=True))
                with result_path.open("wb") as output:
                    subprocess.run(
                        [sys.executable, "-B", RUNNER, self.executable, archive,
                         "--workers", str(self.workers), "--cost-ns", str(self.cost_ns),
                         "--owner-map", map_path], stdout=output, check=True,
                    )
                result = receipt_summary(result_path, self.cost_ns, self.workers)
                reference = self.reference[day]
                for field in ("archive_sha256", "population_sha256", "eligible", "censored", "intrinsic"):
                    if result[field] != reference[field]:
                        raise ValueError(f"development replay changed {field}")
                self.cache[key] = result["recoverable"]
            daily[day.isoformat()] = self.cache[key]
        return daily


def evaluate(training, development, executable, workers, cost_ns, seed, open_ns, repeats):
    if not training or not development or min(development) <= max(training):
        raise ValueError("development dates must follow all training dates")
    if not 1 <= repeats <= 999 or cost_ns <= 0:
        raise ValueError("invalid shift count or constant service cost")
    costs = dict.fromkeys(TYPES, cost_ns)
    with tempfile.TemporaryDirectory() as temporary:
        replay = DevelopmentReplay(executable, development, workers, cost_ns, Path(temporary))
        settings = []
        for bucket_ns in BUCKETS_NS:
            for offset in (0, bucket_ns // 2):
                artifact = fit(training, costs, workers, seed, bucket_ns, open_ns + offset,
                               include_co_burst=True)
                results = {method: replay.evaluate(artifact, method)
                           for method in (*COMPARATORS, "co_burst")}
                settings.append({
                    "bucket_ns": bucket_ns, "offset_ns": offset,
                    "training_objective": artifact["co_burst"], "recoverable_by_day": results,
                })

        anchored = [row for row in settings if row["offset_ns"] == 0]
        selected = min(anchored, key=lambda row: (
            sum(row["recoverable_by_day"]["co_burst"].values()),
            row["bucket_ns"] != DEFAULT_BUCKET_NS, row["bucket_ns"],
        ))
        reference = next(row for row in anchored if row["bucket_ns"] == DEFAULT_BUCKET_NS)
        comparator = min(COMPARATORS, key=lambda method: sum(reference["recoverable_by_day"][method].values()))
        bucket_ns = selected["bucket_ns"]
        artifact = fit(training, costs, workers, seed, bucket_ns, open_ns, include_co_burst=True)
        _, demand, _ = collect_training(training, costs, bucket_ns, open_ns, include_co_burst=True)
        # Freeze the comparator chosen at the reference size across the shifted replays.
        comparison = reference["recoverable_by_day"][comparator]
        comparison_total = sum(comparison.values())
        aligned_gain = comparison_total - sum(selected["recoverable_by_day"]["co_burst"].values())
        controls = []
        for trial in range(1, repeats + 1):
            shift_seed = seed + trial
            shifted = shifted_demand(demand, bucket_ns, shift_seed)
            owners, objective, _ = place_co_burst(shifted, workers, bucket_ns)
            shifted_artifact = {**artifact, "maps": {**artifact["maps"], "co_burst": owners}}
            daily = replay.evaluate(shifted_artifact, "co_burst")
            controls.append({"seed": shift_seed, "recoverable_by_day": daily,
                             "shifted_training_objective_ns_squared": objective,
                             "gain": comparison_total - sum(daily.values())})
        gains = sorted(row["gain"] for row in controls)
        percentile_95 = gains[(95 * len(gains) + 99) // 100 - 1]
        return {
            "schema": 1, "scope": "development_only", "workers": workers, "cost_ns": cost_ns,
            "seed": seed, "open_ns": open_ns, "training": artifact["training"],
            "development": {day.isoformat(): row for day, row in sorted(replay.reference.items())},
            "settings": settings, "selected_bucket_ns": bucket_ns, "comparator": comparator,
            "comparator_bucket_ns": DEFAULT_BUCKET_NS, "comparator_recoverable_by_day": comparison,
            "shift_block_ns": FIVE_MIN_NS, "aligned_gain": aligned_gain, "shift_controls": controls,
            "shift_gain_percentile_95": percentile_95, "aligned_above_shift_percentile": aligned_gain > percentile_95,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--training", nargs=2, action="append", required=True, metavar=("DATE", "RECEIPT"))
    parser.add_argument("--development", nargs=3, action="append", required=True,
                        metavar=("DATE", "RECEIPT", "ARCHIVE"))
    parser.add_argument("--workers", type=int, required=True)
    parser.add_argument("--cost-ns", type=int, required=True)
    parser.add_argument("--open-ns", type=int, required=True)
    parser.add_argument("--seed", type=int, default=1729)
    parser.add_argument("--shifts", type=int, default=99)
    args = parser.parse_args()
    try:
        training = {date.fromisoformat(day): Path(receipt) for day, receipt in args.training}
        development = {date.fromisoformat(day): (Path(receipt), Path(archive))
                       for day, receipt, archive in args.development}
        if len(training) != len(args.training) or len(development) != len(args.development):
            raise ValueError("duplicate input date")
        result = evaluate(training, development, args.executable, args.workers,
                          args.cost_ns, args.seed, args.open_ns, args.shifts)
        json.dump(result, sys.stdout, sort_keys=True, separators=(",", ":"))
        print()
    except (OSError, ValueError, KeyError, IndexError, TypeError, ImportError,
            subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
