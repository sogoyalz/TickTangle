"""Evaluate co-burst bucket settings and shifted-training controls on development data."""

import argparse
from contextlib import ExitStack
from fractions import Fraction
import hashlib
from receipt import validated
import json
import random
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from baselines import TYPES, collect_training, fit, _resolve_directory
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


def directory(stack, path, cost, workers, resolved=None, owner_digest=None):
    totals = None

    def consume(fields):
        nonlocal totals
        if fields[0] == "totals":
            totals = tuple(map(int, fields[1:9]))

    meta, db = stack.enter_context(validated(path, consume))
    if (meta["cost_ns"], meta["workers"]) != (cost, workers):
        raise ValueError("different replay settings")
    if resolved is None:
        if meta["schema"] != 5:
            raise ValueError("expected an unmapped development receipt")
    elif (meta["owner_map_sha256"] != owner_digest or meta["owners"] != resolved["owners"]):
        raise ValueError("replay differs from requested placement")
    _, _, jobs, eligible, _, censored, intrinsic, recoverable = totals
    if not eligible:
        raise ValueError("development replay has no eligible quotes")
    summary = {k: meta[k] for k in ("archive_sha256", "receipt_sha256", "population_sha256", "semantic_sha256")}
    summary.update(jobs=jobs, eligible=eligible, censored=censored, intrinsic=intrinsic, recoverable=recoverable)
    return summary, meta, db


def recount(db, meta, owners, cost):
    """Independent scalar FIFO over every job. Only fully eligible barriers count."""
    by_loc = {loc: owners[name] for loc, name in meta["symbols"].items()}
    ready = [0] * meta["workers"]
    misses = 0
    for loc, arrival, isolated, deadline in db.execute("""
            select j.loc,j.t,j.own,v.deadline from job j
            left join version v on v.id=j.id order by j.id"""):
        worker = by_loc[loc]
        ready[worker] = max(ready[worker], arrival) + cost
        if deadline is not None and isolated < deadline <= ready[worker]:
            misses += 1
    return misses


class DevelopmentReplay:
    def __init__(self, executable, development, workers, cost_ns, folder, stack):
        self.executable = executable
        self.development = development
        self.workers = workers
        self.cost_ns = cost_ns
        self.folder = folder
        self.cache = {}
        self.sessions = {day: directory(stack, receipt, cost_ns, workers)
                         for day, (receipt, _) in development.items()}
        self.reference = {day: session[0] for day, session in self.sessions.items()}
        for field in ("semantic_sha256", "archive_sha256"):
            if len({row[field] for row in self.reference.values()}) != len(development):
                raise ValueError("duplicate development archive")

    def mapped(self, archive, resolved, reference):
        map_path = self.folder / "owners.json"
        result_path = self.folder / "mapped.tsv"
        encoded = json.dumps(resolved, sort_keys=True).encode("ascii")
        map_path.write_bytes(encoded)
        with result_path.open("wb") as output:
            subprocess.run([sys.executable, "-B", RUNNER, self.executable, archive,
                            "--workers", str(self.workers), "--cost-ns", str(self.cost_ns),
                            "--owner-map", map_path], stdout=output, check=True)
        with ExitStack() as stack:
            result, _, _ = directory(stack, result_path, self.cost_ns, self.workers,
                                     resolved, hashlib.sha256(encoded).hexdigest())
        for field in ("archive_sha256", "population_sha256", "semantic_sha256", "eligible", "censored", "intrinsic"):
            if result[field] != reference[field]:
                raise ValueError(f"development replay changed {field}")
        return result["recoverable"]

    def evaluate(self, artifact, method):
        daily = {}
        for day, (_, archive) in sorted(self.development.items()):
            reference, meta, db = self.sessions[day]
            resolved = _resolve_directory(artifact, method, lambda: meta, day)
            key = (day, tuple(sorted(resolved["owners"].items())))
            if key not in self.cache:
                if self.executable is None:
                    self.cache[key] = recount(db, meta, resolved["owners"], self.cost_ns)
                else:
                    self.cache[key] = self.mapped(archive, resolved, reference)
            daily[day.isoformat()] = self.cache[key]
        return daily


def daily_rate(misses, exposure):
    if not exposure or misses.keys() != exposure.keys():
        raise ValueError("incomplete comparison dates")
    for day, n in exposure.items():
        if type(n) is not int or n <= 0 or type(misses[day]) is not int or not 0 <= misses[day] <= n:
            raise ValueError("invalid exposure or miss count")
    return sum(Fraction(misses[d], n) for d, n in exposure.items()) / len(exposure)


def select_settings(settings, exposure):
    keys = {(r["bucket_ns"], r["offset_ns"]) for r in settings}
    if len(keys) != len(settings) or keys != {(b, o) for b in BUCKETS_NS for o in (0, b//2)}:
        raise ValueError("missing or duplicate development comparison")
    for setting in settings:
        results = setting["recoverable_by_day"]
        if set(results) != {*COMPARATORS, "co_burst"}:
            raise ValueError("incomplete comparison arms")
        for counts in results.values():
            daily_rate(counts, exposure)
    anchored = [row for row in settings if row["offset_ns"] == 0]
    selected = min(anchored, key=lambda row: (
        daily_rate(row["recoverable_by_day"]["co_burst"], exposure),
        row["bucket_ns"] != DEFAULT_BUCKET_NS, row["bucket_ns"],
    ))
    reference = next(row for row in anchored if row["bucket_ns"] == DEFAULT_BUCKET_NS)
    comparator = min(COMPARATORS, key=lambda method: daily_rate(reference["recoverable_by_day"][method], exposure))
    return selected, reference, comparator


def evaluate(training, development, executable, workers, cost_ns, seed, open_ns, repeats, *, schema=2):
    if not training or not development or min(development) <= max(training):
        raise ValueError("development dates must follow all training dates")
    if (any(type(v) is not int for v in (workers,cost_ns,seed,open_ns,repeats,schema))
            or not 1 <= repeats <= 999 or not 0 < cost_ns < 2**64 or schema not in (1,2)
            or seed < 0 or not 1 <= workers <= 65535 or not 0 <= open_ns < 86400 * 10**9):
        raise ValueError("invalid development settings")
    costs = dict.fromkeys(TYPES, cost_ns)
    with tempfile.TemporaryDirectory() as temporary, ExitStack() as stack:
        replay = DevelopmentReplay(executable, development, workers, cost_ns, Path(temporary), stack)
        settings = []
        sources = None
        for bucket_ns in BUCKETS_NS:
            for offset in (0, bucket_ns // 2):
                artifact = fit(training, costs, workers, seed, bucket_ns, open_ns + offset,
                               include_co_burst=True, smoothing=schema == 2)
                if sources is not None and sources != artifact["training"]:
                    raise ValueError("training inputs changed between settings")
                sources = artifact["training"]
                results = {method: replay.evaluate(artifact, method)
                           for method in (*COMPARATORS, "co_burst")}
                settings.append({
                    "bucket_ns": bucket_ns, "offset_ns": offset,
                    "training_objective": artifact["co_burst"], "recoverable_by_day": results,
                })

                if schema == 2:
                    settings[-1]["squared_load_control"] = {
                        "training_objective": artifact["squared_load"],
                        "recoverable_by_day": replay.evaluate(artifact, "squared_load"),
                    }

        exposure = {day.isoformat(): row["eligible"] for day, row in replay.reference.items()}
        selected, reference, comparator = select_settings(settings, exposure)
        bucket_ns = selected["bucket_ns"]
        artifact = fit(training, costs, workers, seed, bucket_ns, open_ns, include_co_burst=True)
        _, demand, final_sources = collect_training(training, costs, bucket_ns, open_ns, include_co_burst=True)
        if sources != artifact["training"] or sources != final_sources:
            raise ValueError("training inputs changed before shifts")
        # Freeze the comparator chosen at the reference size across the shifted replays.
        comparison = reference["recoverable_by_day"][comparator]
        comparison_total = daily_rate(comparison, exposure)
        aligned_gain = comparison_total - daily_rate(selected["recoverable_by_day"]["co_burst"], exposure)
        gains = []
        controls = []
        for trial in range(1, repeats + 1):
            shift_seed = seed + trial
            shifted = shifted_demand(demand, bucket_ns, shift_seed)
            owners, objective, _ = place_co_burst(shifted, workers, bucket_ns)
            shifted_artifact = {**artifact, "maps": {**artifact["maps"], "co_burst": owners}}
            daily = replay.evaluate(shifted_artifact, "co_burst")
            gains.append(comparison_total - daily_rate(daily, exposure))
            controls.append({"seed": shift_seed, "recoverable_by_day": daily,
                             "shifted_training_objective_ns_squared": objective,
                             "gain": float(gains[-1])})
        gains.sort()
        percentile_95 = gains[(95 * len(gains) + 99) // 100 - 1]
        return {
            "schema": schema, **({"shift_count": repeats} if schema == 2 else {}),
            "scope": "development_only", "gain_unit": "equal_day_fraction", "workers": workers, "cost_ns": cost_ns,
            "seed": seed, "open_ns": open_ns, "training": artifact["training"],
            "development": {day.isoformat(): row for day, row in sorted(replay.reference.items())},
            "settings": settings, "selected_bucket_ns": bucket_ns, "comparator": comparator,
            "comparator_bucket_ns": DEFAULT_BUCKET_NS, "comparator_recoverable_by_day": comparison,
            "shift_block_ns": FIVE_MIN_NS, "aligned_gain": float(aligned_gain), "shift_controls": controls,
            "shift_gain_percentile_95": float(percentile_95),
            "aligned_above_shift_percentile": (aligned_gain > percentile_95 if schema == 2 else
                                                float(aligned_gain) > float(percentile_95)),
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
