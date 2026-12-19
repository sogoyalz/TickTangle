"""Verify and project private synthetic hardware and manuscript evidence."""
import argparse
from contextlib import redirect_stdout
from pathlib import Path
from statistics import median
import json
import os
import re
import sys
import tempfile

from evidence import ROOT, envelope, require, study, write_lock
sys.path.insert(0, str(ROOT/"tools"))
import manuscript
import native_repeat
import offline_review
import review_source


def timing_comparisons(runs):
    rows = []
    for schedule, (report, clock) in runs.items():
        bounds = {item["pair"]:item for item in clock["comparisons"]}
        trials = [row for row in report["trials"] if row["pair"] and row["paced"]
                  and not row["null"] and row["stride"] == 1 and row["status"] == "ok"]
        for arm in (0, 1):
            residuals = [row["median_finish_minus_model_ns"] for row in trials if row["arm"] == arm]
            require(all(x is not None for x in residuals), "missing native residual")
            rows.append(dict(schedule=schedule, arm=arm, runs=len(residuals),
                             median_ns=median(residuals) if residuals else None,
                             range_ns=[min(residuals), max(residuals)] if residuals else None))
        pairs = []
        for pair in report["exploratory_pairs"]:
            if "invalid" not in pair:
                pair = {**pair, "band":bounds[pair["pair"]]["net"]}
            pairs.append(pair)
        yield dict(schedule=schedule, pairs=pairs, residuals=rows[-2:])


def hardware_projection(build, baseline, attempt, pin, host, host_pin):
    host_info = study.load(host,host_pin)
    require(host_info["schema"] == 1 and host_info["decision"] == "development_only"
            and all(host_info[key] is False for key in ("controlled","counters_verified","exclusive_cores_verified")),
            "expected development-only host preflight")
    with tempfile.TemporaryDirectory() as tmp, redirect_stdout(sys.stderr):
        output = Path(tmp)/"review"
        native_repeat.review(build,baseline,attempt,pin,output)
        record = study.load(output/"review.json")
        review_pin = study.sha(output/"review.json")
    plan = study.load(attempt/"plan.json")
    completed = study.load(attempt/"attempt.json",pin)
    first = native_repeat.read_run(baseline,plan["baseline_pins"],build)
    second = native_repeat.read_run(attempt/"repeat",completed["pins"],build)
    require(record["rows"] == native_repeat.compare(first,second), "gate review changed during projection")
    details = {label:list(timing_comparisons(run)) for label,run in (("baseline",first),("repeat",second))}
    host = {key:value for key,value in host_info.items() if key in
            ("system","machine","logical_cpus","physical_cpus","reasons","decision",
             "controlled","counters_verified","exclusive_cores_verified")}
    return dict(kind="hardware",schema=1,scope="synthetic_repeat",host=host,host_sha256=host_pin,
                review_sha256=review_pin,attempt_sha256=pin,elapsed_ns=record["elapsed_ns"],
                transfer_qualified=False,gates=record["rows"],diagnostics=details)


def build_summary(folder, pin):
    # offline_review.compare validates each step and log before projection.
    review = study.load(folder/"review.json", pin)
    raw_steps = offline_review.read(folder/"steps.jsonl")
    require(offline_review.sha(raw_steps) == review["steps"], "changed step ledger")
    logs = {step["step"]:step["sha256"] for step in map(json.loads, raw_steps.splitlines()) if "sha256" in step}

    def extract(name, pattern):
        raw = offline_review.read(folder/(name+".log"))
        require(offline_review.sha(raw) == logs[name], "changed review log")
        matches = re.findall(pattern, raw.decode("utf-8"), re.MULTILINE)
        require(len(matches) == 1, "missing or ambiguous build information in "+name)
        return matches[0]

    compiler = extract("configure", r"^-- The CXX compiler identification is ([A-Za-z0-9_. -]+)$")
    tests = int(extract("ctest", r"^100% tests passed(?:, 0 tests failed)? out of ([1-9][0-9]*)$"))
    python_tests = sum(int(extract(name, r"^Ran ([1-9][0-9]*) tests? in ")) for name in ("tools","pilot","oracle"))
    system, version = review["environment"]
    return dict(system=system.split("-")[0], compiler=compiler, python=version,
                ctest=tests, python_tests=python_tests, review_sha256=pin)


def portfolio_projection(exe, fit, run, paper, paper_pin, left, right, pins, source, additional=()):
    paired = study.load(paper/"paper.json")
    require(paired["scope"] == "synthetic", "viewer expects a generated study manuscript")
    manuscript.verify(exe,fit,run,paired["freeze_sha256"],paired["evaluation_sha256"],paper,paper_pin)
    runs = [(left,pins[0]), (right,pins[1]), *((Path(path),pin) for path,pin in additional)]
    require(len({folder.resolve() for folder,_ in runs}) == len(runs)
            and len({pin for _,pin in runs}) == len(runs), "repeated review folder or receipt")
    comparisons = [offline_review.compare(left, folder, (pins[0], pin)) for folder,pin in runs[1:]]
    reproduced = dict(matching_files=comparisons[0]["matching_files"],
                      same_environment=all(c["same_environment"] for c in comparisons),
                      same_programs=all(c["same_programs"] for c in comparisons))
    builds = [build_summary(folder,pin) for folder,pin in runs]
    review = study.load(left/"review.json",pins[0])
    source_review = review_source.inspect(source,review["source"])
    ledger = study.load(run/"paired.json")
    primary = ledger["2/300"]
    rows = {date: {key:day["total"][key] for key in
                   ("eligible","rescues","harms","hash_p","cpu_p","net_per_10000")}
            for date,day in primary["days"].items()}
    summary = {key:primary["summary"][key] for key in
               ("equal_day_per_10000","daily_range","practical_pass","fairness")}
    require(manuscript.contents(paper) == paired["files"], "paper changed after reconstruction")
    return dict(kind="portfolio",schema=1,scope="private_synthetic_handoff",paper_sha256=paper_pin,
                files=paired["files"],source_sha256=review["source"],source_counts=source_review["counts"],
                review_sha256=[pin for _,pin in runs],builds=builds,rerun=reproduced,independent_review=False,release_authorized=False,
                summary=summary,days=rows)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="kind",required=True)
    hardware=commands.add_parser("hardware")
    hardware.add_argument("--profile",type=Path)
    hardware.add_argument("--profile-pin")
    hardware.add_argument("--warmup",type=Path)
    hardware.add_argument("--warmup-pin")
    for name in ("build","baseline","attempt","host","output"):
        hardware.add_argument(name,type=Path)
    for name in ("attempt","host"):
        hardware.add_argument("--"+name+"-pin",required=True)
    portfolio=commands.add_parser("portfolio")
    for name in ("exe","fit","run","paper","source","left","right","output"):
        portfolio.add_argument(name,type=Path)
    portfolio.add_argument("--paper-pin",required=True)
    portfolio.add_argument("--rerun-pins",nargs=2,required=True)
    portfolio.add_argument("--additional-review",nargs=2,action="append",default=[],metavar=("FOLDER","PIN"))
    args=parser.parse_args()
    if args.kind=="hardware":
        require((args.profile is None)==(args.profile_pin is None),"provide both profile directory and pin")
        payload=hardware_projection(args.build,args.baseline,args.attempt,args.attempt_pin,args.host,args.host_pin)
        require((args.warmup is None)==(args.warmup_pin is None),"provide warmup directory and pin")
        if args.warmup is not None:
            import warmup
            payload["warmup"]=warmup.verify(args.build.absolute(),args.warmup.absolute(),args.warmup_pin)
            payload["warmup_receipt_sha256"]=args.warmup_pin
        if args.profile is not None:
            import replay_cost
            replay_cost.verify(args.profile.absolute(),{"current":args.build.absolute()},args.profile_pin)
            receipt=study.load(args.profile/"receipt.json",args.profile_pin)
            payload["cost"]=study.load(args.profile/"report.json",receipt["report"])
            payload["cost_receipt_sha256"]=args.profile_pin
    else:
        payload=portfolio_projection(args.exe,args.fit,args.run,args.paper,args.paper_pin,
                                      args.left,args.right,args.rerun_pins,args.source,args.additional_review)
    record=envelope(payload)
    write_lock(args.output,record,private=True)
    print(record["sha256"])


if __name__=="__main__":
    main()
