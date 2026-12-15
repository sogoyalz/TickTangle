"""Check initialized archive timing and train-only fitting on synthetic fixtures."""

import csv
import gzip
import io
import math
import subprocess
import sys
from pathlib import Path

from replay_fixture import fixture


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python/analysis"))
from archive_calibration import TYPES, evaluate


def check_archive(executable):
    archive = gzip.compress(fixture(with_competitor=True, deadline=7), mtime=0)
    command = [executable, "3", "8", "4", "2"]
    measured = subprocess.run(command, input=archive, capture_output=True, check=True, timeout=20)
    rows = list(csv.DictReader(io.StringIO(measured.stdout.decode("ascii"))))
    assert [(int(row["jobs"]), int(row["initialized_orders"])) for row in rows] == [(2, 2), (1, 4)]
    for row in rows:
        assert int(row["jobs"]) == int(row["A"])
        assert int(row["samples"]) == 9
        assert 0 <= float(row["active_min_ns"]) <= float(row["active_median_ns"]) <= float(row["active_max_ns"])

    corrupt = bytearray(archive)
    corrupt[-8] ^= 1
    for args, input_bytes in ((command, corrupt), ([executable, "3", "8", "2", "2"], archive)):
        failed = subprocess.run(args, input=input_bytes, capture_output=True, timeout=20)
        assert failed.returncode and not failed.stdout


def check_fit():
    costs = [31, 32, 17, 18, 19, 26, 54]
    rows = []
    for index in range(9):
        counts = [10 + (10 if item == index else 0) for item in range(7)]
        total = sum(cost * count for cost, count in zip(costs, counts))
        rows.append({"first_ordinal": index * 100 + 1, "last_ordinal": index * 100 + sum(counts),
                     "jobs": sum(counts), "active_median_ns": total, **dict(zip(TYPES, counts))})
    report = evaluate(rows, 7)
    assert report["status"] == "within"
    assert all(math.isclose(report["costs_ns"][kind], cost) for kind, cost in zip(TYPES, costs))

    rows[-1]["active_median_ns"] *= 2
    changed = evaluate(rows, 7)
    assert changed["status"] == "outside" and changed["costs_ns"] == report["costs_ns"]
    assert not changed["holdout"][-1]["within_20pct"]

    for row in rows[:7]:
        row.update(dict.fromkeys(TYPES, 10))
        row["jobs"] = 70
    assert evaluate(rows, 7)["status"] == "unresolved"
    rows[7]["first_ordinal"] = rows[6]["last_ordinal"]
    try:
        evaluate(rows, 7)
    except ValueError as error:
        assert "overlap" in str(error)
    else:
        raise AssertionError("overlapping timing blocks were accepted")


if __name__ == "__main__":
    check_archive(sys.argv[1])
    check_fit()
