"""Build a private browser report from pinned native or paired-study receipts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python/analysis"), str(ROOT / "pilot")]
import clock_review
import study
import study_report
from lock_maps import write_lock
from receipt import require


def native_projection(folder, launch_pin, report_pins):
    path = folder / "launches.jsonl"
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == launch_pin, "launch ledger pin mismatch")
    launches = [json.loads(line) for line in raw.splitlines()]
    require([row["schedule"] for row in launches] == ["aligned", "staggered"],
            "expected one attempt per schedule in launch order")
    finished = []
    for row in launches:
        schedule, status = row["schedule"], row["status"]
        if status == "infrastructure_failure":
            require(set(row) == {"schedule", "status", "reason"} and
                    isinstance(row["reason"], str) and row["reason"].strip() and not report_pins[schedule],
                    "unexplained or contradictory launch failure")
            finished.append(row)
            continue
        require(status in ("qualified", "withheld") and set(row) == {"schedule", "status"}
                and report_pins[schedule], "missing report pin or unsupported launch")
        source = folder / schedule
        pin = report_pins[schedule]
        band = clock_review.review(source, pin)
        report = clock_review.check_inputs(source, pin)
        require(report["plan"]["staggered"] is (schedule == "staggered") and
                status == ("qualified" if report["all_gates_pass"] else "withheld"),
                "schedule or qualification differs from launch ledger")
        trials = [{k: v for k, v in trial.items() if k != "expired_ids"} for trial in report["trials"]]
        finished.append({**row, "pin": pin, "plan": report["plan"], "clock": report["clock"],
                         "epsilon_ns": band["epsilon_ns"], "gates": report["gates"], "trials": trials,
                         "outcomes": report["exploratory_pairs"], "bounds": band["comparisons"]})
    require(path.read_bytes() == raw, "launch ledger changed during verification")
    return dict(schema=1, kind="native", scope="synthetic_development", launch_sha256=launch_pin,
                schedules=finished)


def study_projection(frozen, freeze_pin, evaluation, evaluation_pin):
    record = study.verify_files(evaluation, evaluation_pin)
    require(record["kind"] == "evaluation" and record["freeze_pin"] == freeze_pin,
            "expected evaluation with its original freeze")
    require(record["config"]["inventory"]["scope"] == "synthetic", "synthetic study required by this viewer")
    report = study.load(evaluation / "paired.json", record["outputs"]["paired.json"])
    study_report.validate(report, record, study.TEST, study.SETTINGS)
    if record["valid"]:
        study.verify(evaluation, evaluation_pin, frozen, freeze_pin)
    else:
        previous = study.verify(frozen, freeze_pin)
        require(previous["kind"] == "freeze" and previous["config_sha256"] == record["config_sha256"],
                "incompatible development freeze")
        # An incomplete evaluation has inventory and attempt diagnostics only.
        report = {key:dict(summary=None, days={day: {k: v for k, v in row.items() if k in ("status", "reason")}
                    for day, row in setting["days"].items()}) for key, setting in report.items()}
    config = record["config"]
    return dict(schema=1, kind="study", scope="synthetic", verified=record["valid"],
                freeze_sha256=freeze_pin, evaluation_sha256=evaluation_pin,
                protocol_sha256=config["protocol_sha256"], config_sha256=record["config_sha256"],
                training=config["training"], dates=config["evaluation"], settings=config["settings"],
                report=report)


def envelope(payload):
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return dict(payload=body, sha256=hashlib.sha256(body.encode("utf-8")).hexdigest())


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="kind", required=True)
    native = modes.add_parser("native")
    native.add_argument("folder", type=Path)
    native.add_argument("output", type=Path)
    native.add_argument("--launch-pin", required=True)
    for schedule in ("aligned", "staggered"):
        native.add_argument(f"--{schedule}-pin")
    paired = modes.add_parser("study")
    paired.add_argument("frozen", type=Path)
    paired.add_argument("evaluation", type=Path)
    paired.add_argument("output", type=Path)
    paired.add_argument("--freeze-pin", required=True)
    paired.add_argument("--evaluation-pin", required=True)
    args = parser.parse_args()
    if args.kind == "native":
        payload = native_projection(args.folder, args.launch_pin,
                                    dict(aligned=args.aligned_pin, staggered=args.staggered_pin))
    else:
        payload = study_projection(args.frozen, args.freeze_pin, args.evaluation, args.evaluation_pin)
    record = envelope(payload)
    write_lock(args.output, record, private=True)
    print(record["sha256"])


if __name__ == "__main__":
    main()
