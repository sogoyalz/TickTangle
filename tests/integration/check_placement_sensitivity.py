"""Audit sparse placebo rotations and the development-only sensitivity runner."""

import gzip
import json
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from check_placement_baselines import ROOT, co_burst_training_fixture, run
from replay_fixture import fixture
from sensitivity import FIVE_MIN_NS, shifted_demand

RUNNER = ROOT / "python" / "placement" / "sensitivity.py"


def check_rotations():
    bucket_ns = 100_000
    block_size = FIVE_MIN_NS // bucket_ns
    day = date(2026, 1, 1)
    next_day = date(2026, 1, 2)
    demand = {
        "AAPL": {(day, -3): 8, (day, -1): 2, (day, 0): 9, (day, block_size): 4},
        "NVDA": {(day, -3): 8, (day, -1): 2, (day, 0): 9, (next_day, 0): 3},
        "ZERO": {},
    }

    def profile(data):
        groups = defaultdict(list)
        for symbol, buckets in data.items():
            for (day_key, bucket), work in buckets.items():
                groups[symbol, day_key, bucket // block_size].append(work)
        return {key: sorted(work) for key, work in groups.items()}

    shifted = shifted_demand(demand, bucket_ns, 1730)
    assert profile(shifted) == profile(demand)
    assert shifted["ZERO"] == {}
    reversed_demand = {symbol: dict(reversed(list(buckets.items())))
                       for symbol, buckets in reversed(list(demand.items()))}
    assert shifted == shifted_demand(reversed_demand, bucket_ns, 1730)
    assert shifted != shifted_demand(demand, bucket_ns, 1731)
    assert {bucket for key, bucket in shifted["AAPL"] if key == day and bucket < 0} != {
        bucket for key, bucket in shifted["NVDA"] if key == day and bucket < 0}
    # The same rotation must preserve circular distance between peaks.
    positions = {work: bucket % block_size for (key, bucket), work in shifted["AAPL"].items()
                 if key == day and bucket < 0}
    assert (positions[2] - positions[8]) % block_size == 2


def scale_archive(wire, scale):
    wire = bytearray(wire)
    offset = 0
    while offset < len(wire):
        body_bytes = int.from_bytes(wire[offset:offset + 2], "big")
        timestamp = slice(offset + 7, offset + 13)
        wire[timestamp] = (int.from_bytes(wire[timestamp], "big") * scale).to_bytes(6, "big")
        offset += body_bytes + 2
    return bytes(wire)


def check_experiment(executable, directory):
    cost = 10_000
    training = []
    for day, close in ((1, 20), (2, 21)):
        archive = directory / f"train-{day}.gz"
        archive.write_bytes(gzip.compress(scale_archive(co_burst_training_fixture(close, aligned_time=6), cost), mtime=0))
        receipt = directory / f"train-{day}.tsv"
        receipt.write_bytes(run(executable, archive, cost=cost).stdout)
        training.append(["--training", f"2026-01-0{day}", str(receipt)])
    target = directory / "development.gz"
    target_wire = fixture(with_competitor=True, deadline=7).replace(b"MSFT    ", b"NVDA    ")
    target.write_bytes(gzip.compress(scale_archive(target_wire, cost), mtime=0))
    target_receipt = directory / "development.tsv"
    target_receipt.write_bytes(run(executable, target, cost=cost).stdout)
    base = [sys.executable, "-B", RUNNER, executable, "--workers", "2", "--cost-ns", str(cost),
            "--open-ns", "0"]
    dev = ["--development", "2026-01-03", str(target_receipt), str(target)]
    command = base + training[0] + training[1] + dev
    result = subprocess.run(command, capture_output=True, check=True, timeout=30)
    repeat = subprocess.run(base + training[1] + training[0] + dev,
                            capture_output=True, check=True, timeout=30)
    assert result.stdout == repeat.stdout
    report = json.loads(result.stdout)
    assert report["scope"] == "development_only"
    assert len(report["settings"]) == 6 and len(report["shift_controls"]) == 99
    assert [(row["bucket_ns"], row["offset_ns"]) for row in report["settings"]] == [
        (10_000, 0), (10_000, 5_000), (100_000, 0), (100_000, 50_000),
        (1_000_000, 0), (1_000_000, 500_000),
    ]
    assert report["selected_bucket_ns"] == 100_000 and report["comparator"] == "cpu"
    by_setting = {(row["bucket_ns"], row["offset_ns"]): row for row in report["settings"]}
    assert by_setting[100_000, 0]["recoverable_by_day"]["co_burst"] == {"2026-01-03": 0}
    assert by_setting[100_000, 50_000]["recoverable_by_day"]["co_burst"] == {"2026-01-03": 1}
    assert by_setting[1_000_000, 0]["recoverable_by_day"]["co_burst"] == {"2026-01-03": 1}
    assert report["aligned_gain"] == 1
    assert sorted({row["gain"] for row in report["shift_controls"]}) == [0]
    assert report["shift_gain_percentile_95"] == 0 and report["aligned_above_shift_percentile"]
    assert report["development"]["2026-01-03"]["eligible"] == 1

    early = subprocess.run(command[:-3] + ["2026-01-02", str(target_receipt), str(target)],
                           capture_output=True, timeout=30)
    assert early.returncode and not early.stdout and b"must follow all training dates" in early.stderr


def main():
    check_rotations()
    with tempfile.TemporaryDirectory() as temporary:
        check_experiment(sys.argv[1], Path(temporary))


if __name__ == "__main__":
    main()
