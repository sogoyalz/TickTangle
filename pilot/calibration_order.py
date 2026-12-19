"""Private, synthetic order-sensitivity experiment for the lifecycle benchmark."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"python/analysis"))
from calibration_launches import analyze, capture, parse, COST_FIELDS

SYMBOLS = (1, 64)
ORDERS = ("original", "reverse")
PAIRS = 6
SCHEDULE = [dict(pair=i+1, order=order) for i in range(PAIRS)
            for order in (ORDERS if i % 2 == 0 else ORDERS[::-1])]
SOURCES = ("pilot/calibration_order.py", "python/analysis/calibration_launches.py",
           "tests/integration/check_native_timing.py", "benchmarks/native_timing.cpp")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(data):
    return (json.dumps(data, allow_nan=False, sort_keys=True, indent=2)+"\n").encode()


def save(path, data):
    with path.open("xb") as stream:
        stream.write(data)
    require(path.read_bytes() == data, "incomplete output")


def table(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def sources():
    return {name: sha(ROOT/name) for name in SOURCES}


def plan(executable):
    binary = sha(executable)
    lines = subprocess.check_output([executable, "--training-plan"], timeout=10).decode("ascii").splitlines()
    orders = {}
    require(len(lines) == 2, "expected two training plans")
    for symbols, line in zip(SYMBOLS, lines):
        label, *sequence = map(int, line.split(","))
        require(label == symbols and sorted(sequence) == list(range(32)), "invalid training plan")
        orders[str(symbols)] = sequence
    require(sha(executable) == binary, "benchmark changed during planning")
    return dict(schema=1, scope="synthetic lifecycle order diagnostic", schedule=SCHEDULE,
                original=orders, executable=binary, sources=sources(), threshold=0.20,
                environment=[platform.platform(), platform.python_version(), np.__version__])


def matched_drift(original, reverse):
    """Fit change in block time against change in position, with a launch intercept."""
    require(len(original) == 32 and len(reverse) == 32, "incomplete pair")
    shift = [31-2*i for i in range(32)]
    delta = [b-a for a, b in zip(original, reversed(reverse))]
    # The mean shift is zero. A constant additive launch difference cancels.
    slope = sum(x*y for x, y in zip(shift, delta))/sum(x*x for x in shift)
    return dict(mean_change_ns=sum(delta)/32, fitted_last_minus_first_ns=31*slope)


def sensitivity(training):
    x = np.array([[int(r[k]) for k in "AFECXU"] for r in training])
    y = np.array([float(r["active_median_ns"]) for r in training])
    coefficients = []
    for omit in range(32):
        mask = np.arange(32) != omit
        fit, _, rank, _ = np.linalg.lstsq(x[mask], y[mask], rcond=None)
        require(rank == 6 and np.isfinite(fit).all(), "invalid omission diagnostic")
        coefficients.append(fit)
    return np.array(coefficients)


def checked(raw, specification, order):
    rows = parse(raw)
    results = analyze(rows)
    for n in SYMBOLS:
        actual = [int(row["training_design"]) for row in rows
                  if int(row["symbols"]) == n and row["split"] == "train"]
        normal = specification["original"][str(n)]
        require(actual == (normal if order == "original" else normal[::-1]), "wrong training order")
    return rows, results


def collect(executable, folder):
    specification = plan(executable)
    folder.mkdir(mode=0o700)
    save(folder/"plan.json", canonical(specification))
    print("plan", sha(folder/"plan.json"), flush=True)
    records = []
    for number, item in enumerate(SCHEDULE, 1):
        command = [executable] + (["--reverse-training"] if item["order"] == "reverse" else [])
        entry = dict(**item, launch=number, exit=None, failure=None)
        try:
            require(sha(executable) == specification["executable"], "benchmark changed before launch")
            entry["exit"] = capture(command, folder, number)
            require(sha(executable) == specification["executable"], "benchmark changed after launch")
        except subprocess.TimeoutExpired:
            entry["failure"] = "timeout"
        except (OSError, ValueError) as exc:
            entry["failure"] = type(exc).__name__ + ": " + str(exc)
        for ext in ("csv", "stderr"):
            path = folder/f"{number}.{ext}"
            if not path.exists():
                save(path, b"")
            entry[ext] = sha(path)
        save(folder/f"{number}.json", canonical(entry))
        records.append(sha(folder/f"{number}.json"))
    require(sources() == specification["sources"], "analysis source changed")
    save(folder/"attempts.json", canonical(dict(plan=sha(folder/"plan.json"), records=records)))
    return sha(folder/"attempts.json")


def load(folder, pin):
    names = {"plan.json", "attempts.json"} | {f"{i}.{suffix}" for i in range(1, len(SCHEDULE)+1)
                                              for suffix in ("csv", "stderr", "json")}
    require({p.name for p in folder.iterdir()} == names and all(
        p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1 for p in folder.iterdir()),
        "missing, linked or unexpected attempt files")
    def read(name, expected):
        raw = (folder/name).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == expected, "changed "+name)
        return raw

    def obj(name, expected):
        raw = read(name, expected)
        value = json.loads(raw)
        require(canonical(value) == raw, "noncanonical receipt")
        return value

    receipt = obj("attempts.json", pin)
    spec = obj("plan.json", receipt["plan"])
    require(spec["sources"] == sources() and canonical(spec["schedule"]) == canonical(SCHEDULE)
            and spec["scope"] == "synthetic lifecycle order diagnostic" and spec["threshold"] == 0.20
            and type(spec["schema"]) is int and spec["schema"] == 1, "incompatible plan")
    require(len(receipt["records"]) == len(SCHEDULE), "incomplete launch ledger")
    for n in SYMBOLS:
        seq = spec["original"][str(n)]
        require(all(type(i) is int for i in seq) and sorted(seq) == list(range(32)), "invalid permutation")
    for i, item in enumerate(SCHEDULE, 1):
        record = obj(f"{i}.json", receipt["records"][i-1])
        require(canonical([record["launch"], record["pair"], record["order"]]) ==
                canonical([i, item["pair"], item["order"]]), "launch identity mismatch")
        raw = read(f"{i}.csv", record["csv"])
        read(f"{i}.stderr", record["stderr"])
        yield record, raw, spec


def render(folder, pin, output):
    require(folder.resolve() not in output.resolve().parents, "write outside the attempt")
    launches, holdouts, costs, pairs = [], [], [], []
    training, seen = {}, set()
    for record, raw, spec in load(folder, pin):
        number, order, pair = record["launch"], record["order"], record["pair"]
        identity = dict(launch=number, pair=pair, order=order)
        duplicate = record["csv"] in seen
        seen.add(record["csv"])
        try:
            require(record["failure"] is None, str(record["failure"]))
            require(type(record["exit"]) is int and record["exit"] == 0, "unsuccessful exit")
            require(not duplicate, "duplicate timing stream")
            rows, results = checked(raw, spec, order)
        except (ValueError, AssertionError, csv.Error, np.linalg.LinAlgError, OverflowError) as exc:
            launches.append(dict(**identity, valid=False, reason=str(exc)))
            continue
        launches.append(dict(**identity, valid=True, reason=""))
        for n in SYMBOLS:
            subset = [r for r in rows if int(r["symbols"]) == n]
            train = subset[:32]
            training[pair, order, n] = [float(r["active_median_ns"]) for r in train]
            omitted = sensitivity(train)
            for j, field in enumerate(COST_FIELDS):
                costs.append(dict(**identity, symbols=n, coefficient=field, fitted_ns=subset[32][field],
                                  omission_min_ns=min(omitted[:, j]), omission_max_ns=max(omitted[:, j]),
                                  nonpositive_omissions=int(sum(omitted[:, j] <= 0))))
        for result, row in zip(results, (r for r in rows if r["split"] == "holdout")):
            holdouts.append(dict(**identity, **result, predicted_ns=row["predicted_ns"]))
    files = {"launches.csv": table(launches)}
    complete = all(r["valid"] for r in launches)
    if holdouts:
        files.update({"holdouts.csv": table(holdouts), "costs.csv": table(costs)})
    lines = ["# Synthetic calibration order check", "",
             "Six launch pairs alternate which order runs first. Both holdouts follow the same "
             "32 training mixes, once in the original order and once in reverse. "
             "Each fit uses training medians only. A nonpositive cost leaves both predictions unresolved.",
             "", "[Launches](launches.csv)"]
    if holdouts:
        lines[-1] += " · [Holdouts](holdouts.csv) · [Cost sensitivity](costs.csv)"
    if complete:
        for pair in range(1, PAIRS+1):
            for n in SYMBOLS:
                change = matched_drift(training[pair, "original", n], training[pair, "reverse", n])
                pairs.append(dict(pair=pair, symbols=n, first=SCHEDULE[2*pair-2]["order"], **change))
        files["pairs.csv"] = table(pairs)
        lines += ["", "|Symbols|Order|Within 20%|Outside|Unresolved|",
                  "|---:|---|---:|---:|---:|"]
        for n in SYMBOLS:
            for order in ORDERS:
                statuses = [r["status"] for r in holdouts if r["order"] == order and r["symbols"] == n]
                counts = [statuses.count(s) for s in ("within", "outside", "unresolved")]
                require(sum(counts) == 2*PAIRS, "missing holdout")
                lines.append(f"|{n}|{order}|{counts[0]}|{counts[1]}|{counts[2]}|")
        lines += ["", "For each [pair](pairs.csv), regress reverse minus original time for each "
                  "matched design on its change in position, with an intercept. Multiply the slope "
                  "by 31 to estimate last minus first block time under a linear trend. "
                  "Positive means slower later. These are descriptive ranges across six pairs.", ""]
        for n in SYMBOLS:
            span = [r["fitted_last_minus_first_ns"] for r in pairs if r["symbols"] == n]
            lines.append(f"* {n} symbol{'s' if n > 1 else ''} had a median change of {median(span):.1f} ns "
                         f"per block, ranging from {min(span):.1f} to {max(span):.1f} ns.")
    else:
        lines += ["", "Comparison withheld because at least one scheduled launch failed validation."]
    lines += ["", "Cost ranges omit each training block in turn. The reported fit keeps all blocks. "
              "These ranges describe sensitivity to individual measurements. Holdouts share a fit, "
              "and launches share a machine. This check cannot isolate cache or scheduling effects, "
              "qualify market costs or change the 300 ns assumption.", ""]
    files["REPORT.md"] = "\n".join(lines).encode()
    output.mkdir(mode=0o700)
    for name, raw in files.items():
        save(output/name, raw)
    save(output/"manifest.json", canonical(dict(schema=1, attempts=pin, complete=complete,
         files={name:sha(output/name) for name in files})))
    return complete


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    launch = sub.add_parser("run")
    launch.add_argument("executable", type=Path)
    review = sub.add_parser("review")
    review.add_argument("--pin", required=True)
    for command in (launch, review):
        command.add_argument("attempt", type=Path)
        command.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "run":
        require(not args.output.exists(), "need fresh review folder")
        pin = collect(args.executable.resolve(), args.attempt)
        print("attempt", pin, flush=True)
    else:
        pin = args.pin
    complete = render(args.attempt, pin, args.output)
    print("report", sha(args.output/"manifest.json"), flush=True)
    if not complete:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
