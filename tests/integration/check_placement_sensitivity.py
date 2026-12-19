"""Audit sparse placebo rotations and the development-only sensitivity runner."""

import argparse
import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from check_placement_baselines import ROOT, co_burst_training_fixture, run
from replay_fixture import fixture
from baselines import stable_owner
from lock_maps import refit
from sensitivity import FIVE_MIN_NS, shifted_demand

RUNNER = ROOT / "python" / "placement" / "sensitivity.py"
LOCK_RUNNER = ROOT / "python" / "placement" / "lock_maps.py"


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


def lock_command(*args, check=True):
    return subprocess.run([sys.executable, "-B", LOCK_RUNNER, *args],
                          capture_output=True, check=check, timeout=30)


def check_lock(executable, directory, report_bytes, training, development_receipt, cost):
    report_path = directory / "development.json"
    report_path.write_bytes(report_bytes)
    lock_path = directory / "placement-lock.json"
    second_path = directory / "repeat-lock.json"
    pairs = [["--receipt", args[1], args[2]] for args in training]
    pairs.append(["--receipt", "2026-01-03", str(development_receipt)])
    common = ["freeze", str(report_path), "--evaluation-date", "2026-01-04"]
    command = common + sum(pairs, [])
    lock_command(*command, "--output", lock_path)
    lock_command(*common, *sum(reversed(pairs), []), "--output", second_path)
    frozen = lock_path.read_bytes()
    assert frozen == second_path.read_bytes()
    result = lock_command(*command, "--output", lock_path, check=False)
    assert result.returncode != 0 and lock_path.read_bytes() == frozen

    paths = {date.fromisoformat(day):Path(path) for _,day,path in pairs}
    future = [date(2026,1,4)]
    original = json.loads(report_bytes)
    pin = hashlib.sha256(report_bytes).hexdigest()
    assert refit(report_path, paths, future, report_pin=pin) == json.loads(frozen)
    changed = directory / "changed.json"
    def reject_report(raw, **options):
        changed.write_bytes(raw)
        try:
            refit(changed, paths, future, **options)
        except ValueError:
            return
        raise AssertionError("accepted unsupported development evidence")

    reject_report(report_bytes, report_pin="0"*64)
    reject_report(b'{"seed":1729,' + report_bytes[1:])
    for field,value in (("selected_bucket_ns", 1000000), ("comparator","peak"),
                        ("settings",[]), ("shift_controls",[]), ("workers",True),
                        ("shift_gain_percentile_95",0.25), ("shift_count",98)):
        reject_report(json.dumps({**original, field:value}).encode())
    for path,value in [
            (("settings",0,"recoverable_by_day","cpu","2026-01-03"),0),
            (("settings",0,"squared_load_control","recoverable_by_day","2026-01-03"),1),
            (("shift_controls",2,"seed"),1729),
            (("shift_controls",3,"gain"),1),
            (("development","2026-01-03","eligible"),2)]:
        altered = json.loads(report_bytes)
        node = altered
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
        reject_report(json.dumps(altered).encode())
    legacy = json.loads(report_bytes)
    legacy["schema"] = 1
    del legacy["shift_count"]
    for setting in legacy["settings"]:
        del setting["squared_load_control"]
    changed.write_text(json.dumps(legacy))
    assert refit(changed,paths,future)["maps"] == json.loads(frozen)["maps"]
    lock = json.loads(frozen)
    assert lock["scope"] == "synthetic" and lock["selected_bucket_ns"] == 100_000
    assert lock["comparator"] == "cpu" and lock["cost_ns"] == cost
    assert [row["date"] for row in lock["refit"]] == ["2026-01-01", "2026-01-02", "2026-01-03"]
    assert set(lock["maps"]) == {"hash", "random", "volume", "cpu", "peak", "co_burst"}
    assert all(len(item["owner_sha256"]) == 64 for item in lock["maps"].values())
    reduced_path = directory / "baselines-only.json"
    lock_command(*command, "--baselines-only", "--output", reduced_path)
    assert "co_burst" not in json.loads(reduced_path.read_bytes())["maps"]

    future_archive = directory / "evaluation.gz"
    future_wire = fixture(with_competitor=True, deadline=8).replace(b"MSFT    ", b"TSLA    ")
    future_archive.write_bytes(gzip.compress(scale_archive(future_wire, cost), mtime=0))
    future_receipt = directory / "evaluation.tsv"
    future_receipt.write_bytes(run(executable, future_archive, cost=cost).stdout)
    resolution = ["resolve", lock_path, future_receipt, "--method", "co_burst", "--date"]
    resolved = lock_command(*resolution, "2026-01-04").stdout
    assert resolved == lock_command(*resolution, "2026-01-04").stdout
    owners = json.loads(resolved)
    assert owners["owners"]["TSLA"] == stable_owner("TSLA", lock["seed"], lock["workers"])
    assert "TSLA" not in lock["maps"]["co_burst"]["owners"]
    assert owners["lock_sha256"] == lock["lock_sha256"] and len(owners["owner_sha256"]) == 64
    owner_path = directory / "locked-owners.json"
    owner_path.write_bytes(resolved)
    mapped = run(executable, future_archive, "--owner-map", owner_path, cost=cost).stdout
    assert b"owner_map_sha256\t" in mapped
    wrong_cost = run(executable, future_archive, "--owner-map", owner_path, cost=cost + 1, check=False)
    assert wrong_cost.returncode != 0 and not wrong_cost.stdout
    assert b"service cost differs" in wrong_cost.stderr
    assert lock_command(*resolution, "2026-01-05", check=False).returncode
    owners["owners"]["TSLA"] ^= 1
    owner_path.write_text(json.dumps(owners))
    tampered = run(executable, future_archive, "--owner-map", owner_path, cost=cost, check=False)
    assert tampered.returncode and not tampered.stdout and b"invalid resolved placement digest" in tampered.stderr

    invalid = directory / "invalid-lock.json"
    replacement = [*pairs[:-1], ["--receipt", "2026-01-03", str(future_receipt)]]
    altered_refit = lock_command(*common, *sum(replacement, []), "--output", invalid, check=False)
    assert altered_refit.returncode and b"does not match" in altered_refit.stderr and not invalid.exists()
    extra = lock_command(*command, "--receipt", "2026-01-04", future_receipt,
                         "--output", invalid, check=False)
    assert extra.returncode and not invalid.exists()
    lock["maps"]["co_burst"]["owners"]["AAPL"] ^= 1
    invalid.write_text(json.dumps(lock))
    broken_map = lock_command("resolve", invalid, future_receipt, "--method", "co_burst",
                              "--date", "2026-01-04", check=False)
    assert broken_map.returncode and b"invalid placement lock digest" in broken_map.stderr
    assert lock_path.read_bytes() == frozen
    return frozen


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
    assert report["schema"] == 2 and report["shift_count"] == 99
    assert all("squared_load_control" in row for row in report["settings"])
    assert report["settings"][0]["squared_load_control"]["training_objective"]["objective_ns_squared"] == 38400000000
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
    return check_lock(executable, directory, result.stdout, training, target_receipt, cost)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--write-demo-lock", type=Path)
    args = parser.parse_args()
    check_rotations()
    with tempfile.TemporaryDirectory() as temporary:
        frozen = check_experiment(args.executable, Path(temporary))
    if args.write_demo_lock is not None:
        with args.write_demo_lock.open("xb") as output:
            output.write(frozen)


if __name__ == "__main__":
    main()
