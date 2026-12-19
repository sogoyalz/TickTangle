"""Independent synthetic references for calibration order, failures and offline review."""
import copy
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"pilot"))
import calibration_order as study
from calibration_launches import analyze, parse, capture, FIELDS
from check_native_timing import EXPECTED_HOLDOUTS


def reject(call, reason):
    try:
        call()
    except (ValueError, AssertionError) as exc:
        assert reason in str(exc), str(exc)
    else:
        raise AssertionError("accepted " + reason)


def generated(plan, order, index, negative=False):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(FIELDS)
    # An exactly additive design. V is deliberately late outside the tolerance.
    beta = [80 + index, 100, 25, -1 if negative else 20, 15, 40]
    for n in (1, 64):
        seq = plan["original"][str(n)]
        if order == "reverse":
            seq = seq[::-1]
        for design in [*seq, "M", "V"]:
            train = isinstance(design, int)
            if train:
                f, e, c, x, u = (1536 if design & (1 << j) else 512 for j in range(5))
                counts = [2048-f, f, e, c, x, 2048, u]
            else:
                counts = EXPECTED_HOLDOUTS[design]
            jobs = sum(counts)
            expected = sum(a*b for a, b in zip(counts[:5]+counts[-1:], beta))
            measured = expected*(2 if design == "V" else 1)
            if train:
                result = ["", "", "", design] + [""]*6
            elif negative:
                result = ["", "", "unresolved", "", *beta]
            else:
                result = [expected, 0.5 if design == "V" else 0,
                          "outside" if design == "V" else "within", "", *beta]
            writer.writerow(["train" if train else "holdout", n, "T" if train else design,
                             jobs, 2*n, 9, 1, 100, measured-1, measured, measured+1,
                             measured/jobs, *counts, *result])
    return stream.getvalue().encode()


def reference(exe, root):
    plan = study.plan(exe)
    for order in study.ORDERS:
        command = [exe] + (["--reverse-training"] if order == "reverse" else [])
        raw = subprocess.check_output(command, timeout=120)
        study.checked(raw, plan, order)
        reject(lambda: study.checked(raw, plan, "original" if order == "reverse" else "reverse"),
               "wrong training order")
    for flags in (["--unknown"], ["--training-plan", "--reverse-training"]):
        failed = subprocess.run([exe, *flags], capture_output=True, timeout=10)
        assert failed.returncode and not failed.stdout

    data = generated(plan, "original", 1)
    rows = parse(data)
    original = analyze(rows)
    assert [r["status"] for r in original] == ["within", "outside"]*2
    for field, value, message in (("synthetic_20pct_check", "within", "training outcome"),
                                  ("relative_error", "nan", "training outcome"),
                                  ("clock_min_step_ns", "123", "clock step"),
                                  ("extra", "value", "fields"),
                                  ("active_median_ns", "0", "duration"),
                                  ("active_max_ns", "inf", "number"),
                                  ("samples", "0_9", "count")):
        bad = copy.deepcopy(rows)
        bad[0][field] = value
        reject(lambda: analyze(bad), message)
    reject(lambda: parse(data.replace(b"type,", b"split,", 1)), "header")
    reject(lambda: parse(data + b"\n"), "width")
    reject(lambda: analyze(rows[:-1]), "incomplete")
    unresolved = parse(generated(plan, "original", 1, True))
    assert all(r["status"] == "unresolved" and r["error"] is None for r in analyze(unresolved))
    unresolved[32]["relative_error"] = "0"
    reject(lambda: analyze(unresolved), "unresolved")
    for slope in (-9, 0, 7):
        # Reverse the same heterogeneous blocks and add a constant launch shift.
        base = [5000+j*j for j in range(32)]
        change = study.matched_drift([x+i*slope for i, x in enumerate(base)],
                                     [x+i*slope+200 for i, x in enumerate(reversed(base))])
        assert change == dict(mean_change_ns=200, fitted_last_minus_first_ns=31*slope)

    def interrupted(command, *, stdout, stderr, timeout):
        stdout.write(b"partial")
        stderr.write(b"diagnostic")
        raise subprocess.TimeoutExpired(command, timeout)
    with patch("subprocess.run", interrupted):
        try:
            capture([exe], root, 55)
        except subprocess.TimeoutExpired:
            assert (root/"55.csv").read_bytes() == b"partial"
            assert (root/"55.stderr").read_bytes() == b"diagnostic"
        else:
            raise AssertionError("lost timeout")


def review(exe, root, fail):
    spec = study.plan(exe)
    attempt = root/"attempt"
    report = root/"report"

    def simulate(command, folder, i):
        order = "reverse" if len(command) == 2 else "original"
        raw = generated(spec, order, i, i == 3)
        if fail and i == 2:
            raw = raw[:100]
        if fail and i == 4:
            raw = generated(spec, "reverse", i)
        if fail and i == 5:
            raw = (folder/"1.csv").read_bytes()
        (folder/f"{i}.csv").write_bytes(raw)
        (folder/f"{i}.stderr").write_bytes(b"")
        if fail and i == 6:
            raise subprocess.TimeoutExpired(command, 120)
        return int(fail and i == 1)

    with patch.object(study, "capture", simulate):
        pin = study.collect(exe, attempt)
    for out in (report, root/"repeat"):
        assert study.render(attempt, pin, out) == (not fail)
        assert (out/"pairs.csv").exists() == (not fail)
        assert json.loads((out/"manifest.json").read_bytes())["complete"] == (not fail)
    assert {p.name:p.read_bytes() for p in report.iterdir()} == {
        p.name:p.read_bytes() for p in (root/"repeat").iterdir()}
    with (report/"launches.csv").open() as f:
        launches = list(csv.DictReader(f))
    assert len(launches) == 12
    assert [int(r["launch"]) for r in launches if r["valid"] == "False"] == (
        [1, 2, 4, 5, 6] if fail else [])
    if not fail:
        with (report/"costs.csv").open() as f:
            costs = list(csv.DictReader(f))
        assert len(costs) == 144
        for row in costs:
            for field in ("omission_min_ns", "omission_max_ns"):
                assert abs(float(row[field])-float(row["fitted_ns"])) < 1e-8
            assert int(row["nonpositive_omissions"]) == (32 if float(row["fitted_ns"]) < 0 else 0)
        with (report/"holdouts.csv").open() as f:
            checks = list(csv.DictReader(f))
        assert len(checks) == 48 and sum(r["status"] == "unresolved" for r in checks) == 4
    reject(lambda: study.render(attempt, "0"*64, root/"bad"), "changed attempts")
    for name in ("1.csv", "9.stderr", "3.json", "plan.json"):
        path = attempt/name
        before = path.read_bytes()
        path.write_bytes(before+b" ")
        reject(lambda: study.render(attempt, pin, root/"bad"), "changed "+name)
        path.write_bytes(before)
    (attempt/"12.json").unlink()
    reject(lambda: study.render(attempt, pin, root/"bad"), "missing")
    assert not (root/"bad").exists()


if __name__ == "__main__":
    executable = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        reference(executable, Path(tmp))
    for broken in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            review(executable, Path(tmp), broken)
    print("Verified training order, known slopes, fit sensitivity, launch failures and replay")
