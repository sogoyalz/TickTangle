"""Verify train-only maps and replay against a held-back synthetic archive."""

import gzip
import json
import random
import struct
import subprocess
import sys
import tempfile
from datetime import date
from itertools import product
from pathlib import Path

from replay_fixture import fixture, frame

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python" / "placement"))
from baselines import METHODS, TYPES, fit, pack, random_owners, resolve, stable_owner
from co_burst import place_co_burst, place_squared_load, placement_objective


RUNNER = ROOT / "python" / "analysis" / "replay_receipt.py"


def run(executable, archive, *options, check=True, cost=1):
    return subprocess.run(
        [sys.executable, "-B", RUNNER, executable, archive, "--workers", "2",
         "--cost-ns", str(cost), *options],
        capture_output=True, check=check, timeout=20,
    )


def rows(receipt, prefix):
    return [row.split(b"\t") for row in receipt.splitlines() if row.startswith(prefix + b"\t")]


def check_maps():
    assert stable_owner("AAPL", 1729, 7) == 4
    symbols = ["MSFT", "NVDA", "AAPL", "IBM"]
    first = random_owners(symbols, 1729, 7)
    assert first == random_owners(reversed(symbols), 1729, 7)
    assert first == {"AAPL": 6, "IBM": 1, "MSFT": 6, "NVDA": 3}
    features = {
        "AAPL": {"count": 4, "work_ns": 8, "peak_ns": 3},
        "IBM": {"count": 1, "work_ns": 12, "peak_ns": 3},
        "MSFT": {"count": 2, "work_ns": 6, "peak_ns": 2},
    }
    assert pack(features, 2, "count") == {"AAPL": 0, "MSFT": 1, "IBM": 1}
    assert pack(features, 2, "work_ns") == {"IBM": 0, "AAPL": 1, "MSFT": 1}
    assert pack(features, 2, "peak_ns") == {"IBM": 0, "AAPL": 1, "MSFT": 0}


def brute_objective(demand, owners, workers, bucket_ns):
    buckets = {bucket for symbol in owners for bucket in demand[symbol]}
    return sum(
        max(0, sum(demand[symbol].get(bucket, 0)
                   for symbol in owners if owners[symbol] == worker) - bucket_ns) ** 2
        for worker in range(workers) for bucket in buckets
    )


def brute_greedy(demand, workers, bucket_ns):
    totals = {symbol: sum(buckets.values()) for symbol, buckets in demand.items()}
    owners = {}
    for symbol in sorted(demand, key=lambda key: (-totals[key], key)):
        def ranking(worker):
            assigned = [key for key in owners if owners[key] == worker]
            candidate = {**owners, symbol: worker}
            return (brute_objective(demand, candidate, workers, bucket_ns),
                    sum(totals[key] for key in assigned), len(assigned), worker)

        owners[symbol] = min(range(workers), key=ranking)
    return owners


def check_co_burst_objective():
    demand = {"X": {0: 8}, "Y": {0: 8}, "Z": {1: 8}}
    assert placement_objective(demand, {"X": 0, "Y": 0, "Z": 1}, 10) == 36
    assert placement_objective(demand, {"X": 0, "Y": 1, "Z": 0}, 10) == 0
    owners, objective, discriminated = place_co_burst(demand, 2, 10)
    assert (owners, objective, discriminated) == ({"X": 0, "Y": 1, "Z": 0}, 0, True)
    shifted = {"X": {0: 8}, "Y": {1: 8}, "Z": {0: 8}}
    assert place_co_burst(shifted, 2, 10) == ({"X": 0, "Y": 1, "Z": 1}, 0, True)
    assert place_co_burst({"X": {0: 2}, "Y": {0: 2}}, 2, 10)[1:] == (0, False)
    # No overload at h=100. Smoothing still avoids X and Z sharing a bucket.
    assert place_co_burst(shifted, 2, 100) == ({"X": 0, "Y": 1, "Z": 0}, 0, False)
    assert place_squared_load(shifted, 2) == ({"X": 0, "Y": 1, "Z": 1}, 192, True)
    for assignments in product(range(2), repeat=len(demand)):
        assigned = dict(zip(demand, assignments))
        assert placement_objective(demand, assigned, 10) == brute_objective(demand, assigned, 2, 10)

    rng = random.Random(1729)
    for _ in range(100):
        generated = {
            symbol: {bucket: rng.randrange(1, 16) for bucket in range(5) if rng.randrange(2)}
            for symbol in "ABCDE"
        }
        workers = rng.randrange(1, 5)
        bucket_ns = rng.randrange(5, 16)
        owners, objective, _ = place_co_burst(generated, workers, bucket_ns)
        smooth, squared, _ = place_squared_load(generated, workers)
        assert smooth == brute_greedy(generated, workers, 0)
        assert squared == brute_objective(generated, smooth, workers, 0)
        assert owners == brute_greedy(generated, workers, bucket_ns)
        assert objective == brute_objective(generated, owners, workers, bucket_ns)
        assert place_co_burst(dict(reversed(list(generated.items()))), workers, bucket_ns)[0] == owners


def co_burst_training_fixture(close_time, aligned_time=2):
    symbols = {1: b"AAPL    ", 2: b"IBM     ", 3: b"NVDA    "}
    records = [frame(b"S", 0, 0, b"O")]
    records.extend(frame(b"R", locate, 0, symbol + bytes(20)) for locate, symbol in symbols.items())
    records.append(frame(b"S", 0, 1, b"Q"))
    for locate, timestamp in ((1, aligned_time), (3, aligned_time), (2, 12 + close_time - 20)):
        for order in range(1, 9):
            fields = struct.pack(">QcI8sI", locate * 100 + order, b"B", 10, symbols[locate], 100)
            records.append(frame(b"A", locate, timestamp, fields))
    records.extend([frame(b"S", 0, close_time, b"M"), frame(b"S", 0, close_time + 1, b"C")])
    return b"".join(records)


def check_co_burst_replay(executable, directory, target, target_receipt, original):
    training = {}
    for day, close in ((1, 20), (2, 21)):
        archive = directory / f"burst-train-{day}.gz"
        archive.write_bytes(gzip.compress(co_burst_training_fixture(close), mtime=0))
        receipt = directory / f"burst-train-{day}.tsv"
        receipt.write_bytes(run(executable, archive).stdout)
        training[date(2026, 1, day)] = receipt
    fit_options = (dict.fromkeys(TYPES, 1), 2, 1729, 10, 0)
    baseline = fit(training, *fit_options)
    artifact = fit(training, *fit_options, include_co_burst=True)
    assert artifact == fit(dict(reversed(list(training.items()))), *fit_options, include_co_burst=True)
    assert {method: artifact["maps"][method] for method in METHODS} == baseline["maps"]
    assert artifact["co_burst"] == {
        "objective_ns_squared": 0, "cpu_objective_ns_squared": 72,
        "objective_discriminated": True, "nonempty_symbol_buckets": 6,
    }
    resolved = resolve(artifact, "co_burst", target_receipt, date(2026, 1, 3))
    assert resolved["owners"] == {"AAPL": 0, "MSFT": stable_owner("MSFT", 1729, 2)}
    owner_map = directory / "co_burst.json"
    owner_map.write_text(json.dumps(resolved, sort_keys=True))
    mapped = run(executable, target, "--owner-map", owner_map).stdout
    assert mapped == run(executable, target, "--owner-map", owner_map).stdout
    assert rows(mapped, b"version") == rows(original, b"version")
    assert [(row[1:4], row[5], row[8:]) for row in rows(mapped, b"job")] == [
        (row[1:4], row[5], row[8:]) for row in rows(original, b"job")]


def main():
    check_maps()
    check_co_burst_objective()
    executable = sys.argv[1]
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        training = {}
        for day, deadline in ((1, 6), (2, 8)):
            archive = directory / f"train{day}.gz"
            archive.write_bytes(gzip.compress(fixture(deadline=deadline), mtime=0))
            receipt = directory / f"train{day}.tsv"
            receipt.write_bytes(run(executable, archive).stdout)
            training[date(2026, 1, day)] = receipt
        costs = dict.fromkeys(TYPES, 1)
        artifacts = fit(training, costs, 2, 1729, 2, 0)
        assert artifacts == fit(dict(reversed(list(training.items()))), costs, 2, 1729, 2, 0)
        assert artifacts["features"] == {"AAPL": {"count": 10, "work_ns": 10, "peak_ns": 4}}
        assert artifacts["maps"]["volume"] == artifacts["maps"]["cpu"]
        assert artifacts["peak_headroom_ns_by_worker"] == [-2, 2]
        assert fit(training, costs, 2, 1729, 2, 2)["features"] == artifacts["features"]
        weighted = fit(training, {**costs, "A": 5}, 2, 1729, 2, 0)
        assert weighted["features"]["AAPL"] == {"count": 10, "work_ns": 50, "peak_ns": 20}

        target = directory / "target.gz"
        target.write_bytes(gzip.compress(fixture(with_competitor=True, deadline=7), mtime=0))
        original = run(executable, target).stdout
        target_receipt = directory / "target.tsv"
        target_receipt.write_bytes(original)
        try:
            resolve(artifacts, "volume", target_receipt, date(2026, 1, 2))
        except ValueError:
            pass
        else:
            raise AssertionError("resolved a target within the training interval")

        for method in METHODS:
            resolved = resolve(artifacts, method, target_receipt, date(2026, 1, 3))
            assert resolved["owners"]["AAPL"] == artifacts["maps"][method]["AAPL"]
            assert resolved["owners"]["MSFT"] == stable_owner("MSFT", 1729, 2)
            owner_map = directory / f"{method}.json"
            owner_map.write_text(json.dumps(resolved, sort_keys=True))
            mapped = run(executable, target, "--owner-map", owner_map).stdout
            assert rows(mapped, b"ticktangle_replay_receipt")[0][-1] == b"6"
            assert rows(mapped, b"owner_map_sha256")
            assert {row[-1].decode().rstrip(): int(row[2]) for row in rows(mapped, b"owner")} == resolved["owners"]
            assert [(row[1:4], row[5], row[8:]) for row in rows(mapped, b"job")] == [
                (row[1:4], row[5], row[8:]) for row in rows(original, b"job")]
            assert rows(mapped, b"version") == rows(original, b"version")
            assert mapped == run(executable, target, "--owner-map", owner_map).stdout

        check_co_burst_replay(executable, directory, target, target_receipt, original)
        assert json.loads(json.dumps(artifacts)) == fit(training, costs, 2, 1729, 2, 0)
        target.write_bytes(gzip.compress(fixture(with_competitor=True, deadline=7), mtime=1))
        rejected = run(executable, target, "--owner-map", owner_map, check=False)
        assert rejected.returncode and not rejected.stdout


if __name__ == "__main__":
    main()
