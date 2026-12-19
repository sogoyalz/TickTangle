"""Fit deterministic placement baselines from explicitly named training receipts."""

import argparse
from receipt import validate_receipt
import hashlib
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from co_burst import place_co_burst, place_squared_load, placement_objective

METHODS = ("hash", "random", "volume", "cpu", "peak")
PLACEMENT_METHODS = (*METHODS, "co_burst", "squared_load")
TYPES = "AFECXDU"
VENUE = "XNAS"


def stable_owner(symbol, seed, workers, *, venue=VENUE):
    digest = hashlib.sha256(f"{seed}:{venue}:{symbol}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % workers


def random_owners(symbols, seed, workers):
    from numpy.random import PCG64

    generator = PCG64(seed)
    # Rejection sampling makes the raw 64-bit generator uniform for any W.
    limit = (1 << 64) // workers * workers
    owners = {}
    for symbol in sorted(symbols):
        draw = generator.random_raw()
        while draw >= limit:
            draw = generator.random_raw()
        owners[symbol] = draw % workers
    return owners


def pack(features, workers, weight):
    loads = [0] * workers
    sizes = [0] * workers
    owners = {}
    for symbol in sorted(features, key=lambda key: (
        -features[key][weight], -features[key]["work_ns"] if weight == "peak_ns" else 0, key
    )):
        worker = min(range(workers), key=lambda index: (loads[index], sizes[index], index))
        owners[symbol] = worker
        loads[worker] += features[symbol][weight]
        sizes[worker] += 1
    return owners


def read_receipt(path, consume, *, digest_field="receipt_sha256"):
    if digest_field == "receipt_sha256":
        return validate_receipt(path, consume)["receipt_sha256"]
    digest = hashlib.sha256()
    marker = (digest_field + "\t").encode("ascii")
    with path.open("rb") as source:
        for raw in source:
            if not raw.endswith(b"\n"):
                raise ValueError("receipt line lacks its canonical newline")
            if raw.startswith(marker):
                if raw != marker + f"{digest.hexdigest()}\n".encode("ascii") or source.read(1):
                    raise ValueError("invalid replay receipt digest")
                return digest.hexdigest()
            digest.update(raw)
            consume(raw[:-1].decode("ascii").split("\t"))
    raise ValueError("receipt has no final digest")


def load_day(path, costs, bucket_ns, open_ns):
    symbols = {}
    daily = {}
    buckets = Counter()
    expected_jobs = expected_symbols = None
    jobs = 0
    archive_hash = None
    schema = None

    def consume(fields):
        nonlocal expected_jobs, expected_symbols, jobs, archive_hash, schema
        kind = fields[0]
        if kind == "ticktangle_replay_receipt":
            schema = fields[1]
        elif kind == "archive_sha256":
            archive_hash = fields[1]
        elif kind == "totals":
            expected_symbols, expected_jobs = map(int, fields[2:4])
        elif kind == "owner":
            locate, symbol = int(fields[1]), fields[3].rstrip(" ")
            if locate in symbols or symbol in daily or not symbol:
                raise ValueError("duplicate or empty training stock")
            symbols[locate] = symbol
            daily[symbol] = {"count": 0, "work_ns": 0, "peak_ns": 0}
        elif kind == "job":
            symbol = symbols[int(fields[2])]
            cost = costs[fields[3]]
            arrival_ns = int(fields[5])
            job_bucket = (arrival_ns - open_ns) // bucket_ns
            buckets[symbol, job_bucket] += cost
            daily[symbol]["count"] += 1
            daily[symbol]["work_ns"] += cost
            jobs += 1

    meta = validate_receipt(path, consume)
    receipt_hash = meta["receipt_sha256"]
    if schema not in ("5", "6") or not archive_hash or jobs != expected_jobs or len(symbols) != expected_symbols:
        raise ValueError("training receipt inventory does not reconcile")
    for (symbol, _), work in buckets.items():
        daily[symbol]["peak_ns"] = max(work, daily[symbol]["peak_ns"])
    return daily, buckets, archive_hash, receipt_hash, meta["semantic_sha256"]


def collect_training(training, costs, bucket_ns, open_ns, *, include_co_burst):
    features = {}
    demand = {}
    sources = []
    archives = set()
    for day, path in sorted(training.items()):
        daily, buckets, archive_hash, receipt_hash, semantic = load_day(path, costs, bucket_ns, open_ns)
        if archive_hash in archives or semantic in archives:
            raise ValueError("training archive was supplied more than once")
        archives.update((archive_hash, semantic))
        sources.append({"date": day.isoformat(), "archive_sha256": archive_hash,
                        "receipt_sha256": receipt_hash, "semantic_sha256": semantic})
        for symbol, values in daily.items():
            feature = features.setdefault(symbol, {"count": 0, "work_ns": 0, "peak_ns": 0})
            feature["count"] += values["count"]
            feature["work_ns"] += values["work_ns"]
            feature["peak_ns"] = max(feature["peak_ns"], values["peak_ns"])
        if include_co_burst:
            for symbol in daily:
                demand.setdefault(symbol, {})
            for (symbol, bucket), work in buckets.items():
                demand[symbol][day, bucket] = work

    return features, demand, sources


def fit(training, costs, workers, seed, bucket_ns, open_ns, *, include_co_burst=False, smoothing=False):
    if not training or not 1 <= workers <= 65535 or seed < 0 or bucket_ns <= 0 or open_ns < 0:
        raise ValueError("invalid training or placement settings")
    if set(costs) != set(TYPES) or any(type(value) is not int or value <= 0 for value in costs.values()):
        raise ValueError("supply positive integer costs for all seven order updates")

    features, demand, sources = collect_training(
        training, costs, bucket_ns, open_ns, include_co_burst=include_co_burst or smoothing
    )
    maps = {
        "hash": {symbol: stable_owner(symbol, seed, workers) for symbol in features},
        "random": random_owners(features, seed, workers),
        "volume": pack(features, workers, "count"),
        "cpu": pack(features, workers, "work_ns"),
        "peak": pack(features, workers, "peak_ns"),
    }
    peak_loads = [0] * workers
    for symbol, worker in maps["peak"].items():
        peak_loads[worker] += features[symbol]["peak_ns"]
    artifact = {"schema": 1, "venue": VENUE, "workers": workers, "seed": seed, "costs_ns": costs,
            "bucket_ns": bucket_ns, "open_ns": open_ns, "training": sources,
            "features": features, "maps": maps, "peak_load_ns_by_worker": peak_loads,
            "peak_headroom_ns_by_worker": [bucket_ns - load for load in peak_loads]}
    if include_co_burst:
        owners, objective, discriminated = place_co_burst(demand, workers, bucket_ns)
        maps["co_burst"] = owners
        artifact["co_burst"] = {
            "objective_ns_squared": objective,
            "cpu_objective_ns_squared": placement_objective(demand, maps["cpu"], bucket_ns),
            "objective_discriminated": discriminated,
            "nonempty_symbol_buckets": sum(map(len, demand.values())),
        }
    if smoothing:
        owners, objective, discriminated = place_squared_load(demand, workers)
        maps["squared_load"] = owners
        artifact["squared_load"] = {
            "objective_ns_squared": objective,
            "cpu_objective_ns_squared": placement_objective(demand, maps["cpu"], 0),
            "objective_discriminated": discriminated,
            "excess_ns_squared": placement_objective(demand, owners, bucket_ns),
        }
    return artifact


def resolve(artifact, baseline, receipt, target_date):
    return _resolve_directory(artifact, baseline, lambda: validate_receipt(receipt), target_date)


def _resolve_directory(artifact, baseline, read_validated, target_date):
    """Only for metadata produced by the strict receipt reader in this process."""
    if artifact["schema"] != 1 or artifact["venue"] != VENUE or baseline not in PLACEMENT_METHODS or baseline not in artifact["maps"]:
        raise ValueError("unsupported placement map")
    owners = artifact["maps"][baseline]
    meta = read_validated()
    symbols = meta["symbols"].values()
    archive_hash = meta["archive_sha256"]
    if any(archive_hash == row["archive_sha256"] or meta["semantic_sha256"] == row.get("semantic_sha256")
           for row in artifact["training"]):
        raise ValueError("target archive is already in the training set")
    if target_date <= max(date.fromisoformat(row["date"]) for row in artifact["training"]):
        raise ValueError("target date must follow all training dates")
    workers = artifact["workers"]
    return {
        "schema": 1, "archive_sha256": archive_hash, "workers": workers, "baseline": baseline,
        "target_date": target_date.isoformat(),
        "fit_sha256": hashlib.sha256(
            json.dumps(artifact, sort_keys=True, separators=(",", ":")).encode("ascii")
        ).hexdigest(),
        "owners": {symbol: owners[symbol] if symbol in owners else
                   stable_owner(symbol, artifact["seed"], workers) for symbol in sorted(symbols)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    train = commands.add_parser("fit")
    train.add_argument("--training", action="append", required=True, metavar="DATE=RECEIPT")
    train.add_argument("--workers", type=int, required=True)
    train.add_argument("--seed", type=int, default=1729)
    train.add_argument("--bucket-ns", type=int, default=100_000)
    train.add_argument("--open-ns", type=int, required=True)
    train.add_argument("--co-burst", action="store_true", help="include the experimental co-burst map")
    train.add_argument("--squared-load", action="store_true", help="include the smoothing control")
    train.add_argument("--costs", type=Path, help="JSON mapping of ITCH types to ns, defaults to one")
    target = commands.add_parser("resolve")
    target.add_argument("artifact", type=Path)
    target.add_argument("target", type=Path)
    target.add_argument("--target-date", type=date.fromisoformat, required=True)
    target.add_argument("--baseline", choices=PLACEMENT_METHODS, required=True)
    args = parser.parse_args()

    try:
        if args.command == "fit":
            training = {}
            for source in args.training:
                day, path = source.split("=", 1)
                day = date.fromisoformat(day)
                if day in training:
                    raise ValueError("duplicate training date")
                training[day] = Path(path)
            costs = json.loads(args.costs.read_text()) if args.costs else dict.fromkeys(TYPES, 1)
            result = fit(training, costs, args.workers, args.seed, args.bucket_ns, args.open_ns,
                         include_co_burst=args.co_burst, smoothing=args.squared_load)
        else:
            result = resolve(json.loads(args.artifact.read_text()), args.baseline, args.target, args.target_date)
        json.dump(result, sys.stdout, sort_keys=True, separators=(",", ":"))
        print()
    except (OSError, ValueError, KeyError, IndexError, TypeError, ImportError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
