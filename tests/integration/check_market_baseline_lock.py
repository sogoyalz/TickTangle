"""Verify the frozen baseline fitter with generated receipts only."""

import gzip
import json
import subprocess
import sys
import tempfile
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

from check_placement_baselines import RUNNER, TYPES, co_burst_training_fixture, fit, run, stable_owner
from lock_maps import digest
from market_baseline_lock import (BUCKET_NS, COST_NS, DEVELOPMENT_DATES, EVALUATION_DATES, OPEN_NS,
                                  PROTOCOL_SHA256, SEED, WORKER_COUNTS, fit_market_baselines)
from replay_fixture import fixture


def check_rejected(receipts, message):
    try:
        fit_market_baselines(receipts)
    except ValueError as error:
        assert message in str(error), str(error)
    else:
        raise AssertionError(f"invalid input accepted: {message}")


def check_locked_replay(executable, directory, target, lock):
    archive = directory / "evaluation.gz"
    archive.write_bytes(gzip.compress(fixture(with_competitor=True).replace(b"MSFT    ", b"TSLA    "), mtime=0))
    other = directory / "other.gz"
    other.write_bytes(gzip.compress(fixture(with_competitor=True, deadline=8).replace(b"MSFT    ", b"TSLA    "),
                                    mtime=0))
    receipt = directory / "evaluation.tsv"
    receipt.write_bytes(run(executable, archive, cost=COST_NS).stdout)

    def replay(lock_file=target, pinned=lock["lock_sha256"], day=EVALUATION_DATES[0],
               method="cpu", cost=COST_NS, workers=2, source=archive, directory_receipt=receipt):
        return subprocess.run(
            [sys.executable, "-B", RUNNER, executable, source, "--cost-ns", str(cost), "--workers", str(workers),
             "--phase7-lock", lock_file, "--lock-sha256", pinned, "--target-date", day.isoformat(),
             "--baseline", method, "--directory-receipt", directory_receipt], capture_output=True, timeout=20)

    def require_rejected(result, message):
        assert result.returncode != 0 and result.stdout == b"", result.stdout
        assert message in result.stderr, result.stderr

    for workers in WORKER_COUNTS:
        for method in ("cpu", "hash"):
            result = replay(method=method, workers=workers)
            assert result.returncode == 0, result.stderr
            assert result.stdout.startswith(b"ticktangle_replay_receipt\t6\n")
            assert b"owner_map_sha256\t" in result.stdout
            fallback = stable_owner("TSLA", SEED, workers)
            assert f"owner\t2\t{fallback}\tTSLA    \n".encode("ascii") in result.stdout
    first, second = replay(), replay()
    assert first.returncode == second.returncode == 0 and first.stdout == second.stdout
    require_rejected(replay(day=EVALUATION_DATES[-1] + timedelta(days=1)), b"outside the Phase 7 evaluation set")
    require_rejected(replay(cost=COST_NS + 1), b"service cost differs")
    require_rejected(replay(workers=3), b"outside the Phase 7 lock")
    require_rejected(replay(directory_receipt=directory / "fixture-0.tsv"), b"already in the training set")
    require_rejected(replay(source=other), b"resolved for a different archive")

    tampered = deepcopy(lock)
    entry = tampered["fits"]["2"]
    owner = entry["fit"]["maps"]["cpu"]
    owner["AAPL"] ^= 1
    file = directory / "edited-lock.json"
    file.write_text(json.dumps(tampered))
    require_rejected(replay(lock_file=file), b"invalid Phase 7 lock digest")

    entry["fit_sha256"] = digest(entry["fit"])
    del tampered["lock_sha256"]
    tampered["lock_sha256"] = digest(tampered)
    file.write_text(json.dumps(tampered))
    require_rejected(replay(lock_file=file, pinned=tampered["lock_sha256"]), b"invalid frozen Phase 7 owner map")

    entry["owner_sha256"]["cpu"] = digest(owner)
    del tampered["lock_sha256"]
    tampered["lock_sha256"] = digest(tampered)
    file.write_text(json.dumps(tampered))
    require_rejected(replay(lock_file=file), b"invalid Phase 7 lock digest")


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
    check_locked_replay(executable, directory, target, lock)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        main(Path(sys.argv[1]), Path(work))
