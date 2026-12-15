"""Verify the frozen baseline fitter with generated receipts only."""

import gzip
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from check_placement_baselines import TYPES, co_burst_training_fixture, fit, run
from lock_maps import digest
from market_baseline_lock import (BUCKET_NS, COST_NS, DEVELOPMENT_DATES, EVALUATION_DATES, OPEN_NS,
                                  PROTOCOL_SHA256, SEED, WORKER_COUNTS, fit_market_baselines)


def check_rejected(receipts, message):
    try:
        fit_market_baselines(receipts)
    except ValueError as error:
        assert message in str(error), str(error)
    else:
        raise AssertionError(f"invalid input accepted: {message}")


def main(executable, directory):
    receipts = {}
    for index, day in enumerate(DEVELOPMENT_DATES):
        archive = directory / f"fixture-{index}.gz"
        archive.write_bytes(gzip.compress(co_burst_training_fixture(20 + index, aligned_time=6), mtime=0))
        receipt = directory / f"fixture-{index}.tsv"
        receipt.write_bytes(run(executable, archive, cost=COST_NS).stdout)
        receipts[day] = receipt

    lock = fit_market_baselines(receipts)
    assert lock == fit_market_baselines(dict(reversed(list(receipts.items()))))
    assert lock["protocol_sha256"] == PROTOCOL_SHA256
    assert lock["lock_sha256"] == digest({key: value for key, value in lock.items() if key != "lock_sha256"})
    for workers in WORKER_COUNTS:
        reference = fit(receipts, dict.fromkeys(TYPES, COST_NS), workers, SEED, BUCKET_NS, OPEN_NS)
        entry = lock["fits"][str(workers)]
        assert entry["fit_sha256"] == digest(entry["fit"])
        for method in ("cpu", "hash"):
            expected = reference["maps"][method]
            assert entry["fit"]["maps"][method] == expected
            assert entry["owner_sha256"][method] == digest(expected)

    first, second, *_ = DEVELOPMENT_DATES
    check_rejected({day: path for day, path in receipts.items() if day != first}, "exactly the five")
    check_rejected({**receipts, EVALUATION_DATES[0]: receipts[first]}, "exactly the five")
    check_rejected({**receipts, first: receipts[second]}, "duplicate development archive")
    invalid = directory / "invalid.tsv"
    invalid.write_bytes(receipts[first].read_bytes().replace(b"config\t300", b"config\t301", 1))
    check_rejected({**receipts, first: invalid}, "invalid replay receipt digest")
    wrong_cost = directory / "wrong-cost.tsv"
    wrong_cost.write_bytes(run(executable, directory / "fixture-0.gz", cost=COST_NS + 1).stdout)
    check_rejected({**receipts, first: wrong_cost}, "settings differ")

    script = Path(__file__).resolve().parents[2] / "python/placement/market_baseline_lock.py"
    target = directory / "lock.json"
    command = [sys.executable, "-B", script, "--output", target]
    for day, receipt in receipts.items():
        command.extend(["--receipt", day.isoformat(), receipt])
    subprocess.run(command, check=True, capture_output=True, timeout=20)
    original = target.read_bytes()
    assert json.loads(original) == lock
    repeated = subprocess.run(command, capture_output=True, timeout=20)
    assert repeated.returncode != 0 and target.read_bytes() == original


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        main(Path(sys.argv[1]), Path(work))
