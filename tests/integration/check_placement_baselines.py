"""Verify train-only maps and replay against a held-back synthetic archive."""

import gzip
import json
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from replay_fixture import fixture

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python" / "placement"))
from baselines import METHODS, TYPES, fit, pack, random_owners, resolve, stable_owner


RUNNER = ROOT / "python" / "analysis" / "replay_receipt.py"


def run(executable, archive, *options, check=True):
    return subprocess.run(
        [sys.executable, "-B", RUNNER, executable, archive, "--workers", "2",
         "--cost-ns", "1", *options],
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


def main():
    check_maps()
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

        assert json.loads(json.dumps(artifacts)) == fit(training, costs, 2, 1729, 2, 0)
        target.write_bytes(gzip.compress(fixture(with_competitor=True, deadline=7), mtime=1))
        rejected = run(executable, target, "--owner-map", owner_map, check=False)
        assert rejected.returncode and not rejected.stdout


if __name__ == "__main__":
    main()
