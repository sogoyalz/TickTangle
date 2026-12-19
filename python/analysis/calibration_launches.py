"""Collect complete synthetic launches. Preserve every original CSV and exit status."""
import argparse
import csv
import io
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from statistics import median

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tests/integration"))
from check_native_timing import check_symbols, COST_FIELDS, TYPES

FIELDS = ("split", "symbols", "type", "jobs", "initialized_orders", "samples",
          "clock_min_step_ns", "empty_median_ns", "active_min_ns", "active_median_ns",
          "active_max_ns", "median_ns_per_job", *TYPES, "predicted_ns", "relative_error",
          "synthetic_20pct_check", "training_design", *COST_FIELDS)


def parse(raw):
    stream = csv.reader(io.StringIO(raw.decode("ascii"), newline=""), strict=True)
    if tuple(next(stream, [])) != FIELDS:
        raise ValueError("incorrect calibration header")
    rows = []
    for fields in stream:
        if len(fields) != len(FIELDS):
            raise ValueError("incorrect calibration row width")
        rows.append(dict(zip(FIELDS, fields)))
    return rows


def validate_layout(rows):
    if len(rows) != 68:
        raise ValueError("incomplete calibration table")
    for index, row in enumerate(rows):
        if set(row) != set(FIELDS) or any(not isinstance(v, str) for v in row.values()):
            raise ValueError("invalid calibration fields")
        pos = index % 34
        if row["symbols"] != ("1" if index < 34 else "64") or row["type"] != (
                "T" if pos < 32 else "M" if pos == 32 else "V"):
            raise ValueError("incorrect symbol or holdout order")
        if row["clock_min_step_ns"] != rows[0]["clock_min_step_ns"]:
            raise ValueError("inconsistent clock step in launch")
        if pos < 32 and (row["relative_error"] or row["synthetic_20pct_check"]):
            raise ValueError("unexpected training outcome")
        if row["synthetic_20pct_check"] == "unresolved" and row["relative_error"]:
            raise ValueError("unresolved fit carries an error estimate")
        for key in ("jobs", "initialized_orders", "samples", *TYPES):
            if not re.fullmatch(r"0|[1-9][0-9]*", row[key]):
                raise ValueError("invalid calibration count")
        if pos < 32 and not re.fullmatch(r"0|[1-9][0-9]*", row["training_design"]):
            raise ValueError("invalid training design")
        for key in (*FIELDS[6:12], "relative_error", "predicted_ns", *COST_FIELDS):
            value = row[key]
            if value and (not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:e[+-]?[0-9]+)?", value)
                          or not math.isfinite(float(value))):
                raise ValueError("invalid calibration number")
        if float(row["active_median_ns"]) <= 0:
            raise ValueError("unmeasurable calibration duration")


def analyze(rows):
    validate_layout(rows)
    results = []
    for symbols in (1, 64):
        check_symbols(rows, symbols)
        subset = [r for r in rows if int(r["symbols"]) == symbols]
        train = [r for r in subset if r["split"] == "train"]
        x = np.array([[int(r[k]) for k in "AFECXU"] for r in train])
        y = np.array([float(r["active_median_ns"]) for r in train])
        beta, _, rank, singular = np.linalg.lstsq(x, y, rcond=None)
        if rank != 6 or not np.isfinite(beta).all():
            raise ValueError("invalid synthetic training design or fit")
        if any(subset[-1][key] != subset[-2][key] for key in COST_FIELDS):
            raise ValueError("holdouts must share the same fit")
        for holdout in subset[-2:]:
            if holdout["split"] != "holdout" or not np.allclose(beta, [float(holdout[k]) for k in COST_FIELDS]):
                raise ValueError("unexpected holdout order or disagreement with independent fit")
            results.append(dict(symbols=symbols, holdout=holdout["type"], rank=int(rank),
                                condition=float(singular[0]/singular[-1]), minimum_cost=float(min(beta)),
                                max_training_residual=float(max(abs(x@beta-y)/y)),
                                max_step_fraction=max(float(r["clock_min_step_ns"])/float(r["active_median_ns"]) for r in subset),
                                median_empty_fraction=median(float(r["empty_median_ns"])/float(r["active_median_ns"]) for r in subset),
                                observed_ns=float(holdout["active_median_ns"]),
                                status=holdout["synthetic_20pct_check"],
                                error=float(holdout["relative_error"]) if holdout["relative_error"] else None))
    if any(isinstance(v, float) and not math.isfinite(v) for r in results for v in r.values()):
        raise ValueError("nonfinite calibration diagnostic")
    return results


def capture(command, folder, number):
    """Keep raw streams even on a timeout or an invalid measurement."""
    stdout = folder/f"{number}.csv"
    stderr = folder/f"{number}.stderr"
    with stdout.open("xb") as out, stderr.open("xb") as err:
        run = subprocess.run(command, stdout=out, stderr=err, timeout=120)
    return run.returncode


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    checks = Counter()
    with (args.output/"attempts.jsonl").open("x") as log:
        for i in range(1, 6):
            entry = {"launch": i}
            try:
                code = capture([args.executable.resolve()], args.output, i)
                entry.update(exit=code, stderr=(args.output/f"{i}.stderr").read_text(errors="replace"))
                if code:
                    raise ValueError(f"native_timing exited with {code}")
                rows = parse((args.output/f"{i}.csv").read_bytes())
                entry["observations"] = analyze(rows)
                json.dumps(entry, allow_nan=False)
                checks.update(r["status"] for r in entry["observations"])
            except Exception as error:
                entry.pop("observations", None)
                entry["infrastructure_failure"] = f"{type(error).__name__}: {error}"
            print(json.dumps(entry, allow_nan=False), file=log, flush=True)
    print(checks)
    from figures import plot
    labels = []
    with (args.output/"attempts.jsonl").open() as log:
        for line in log:
            run = json.loads(line)
            for row in run.get("observations", []):
                if row["error"] is not None:
                    labels.append((f'Run {run["launch"]} · {row["symbols"]} stocks · {row["holdout"]}', 100*row["error"]))
    plot(args.output/"errors.svg", "Synthetic calibration · absolute error (%) · 20% limit", labels)
    if sum(checks.values()) != 20:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
