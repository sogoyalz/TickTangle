"""Private synthetic repeat with fixed inputs, an idle interval and complete gate accounting."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

import clock_review
from clock_review import native, study, require, digest, write_lock

NAMES = ("aligned","staggered")
QUIET = 60
BINARIES = ("native_probe_matrix","native_clock_probe","replay_rows")


def check_plan(plan, name, build):
    wanted = {key:study.sha(build/key) for key in BINARIES}
    wanted["native_experiment.py"] = study.sha(Path(native.__file__))
    wanted["synthetic.gz"] = hashlib.sha256(native.fixture(name=="staggered")).hexdigest()
    require(plan["inputs"]==wanted and plan["pairs"]==10 and plan["capacity"]==8192
            and plan["staggered"] is (name=="staggered") and plan["platform"]==platform.platform()
            and plan["version"]==platform.python_version(),"different build, schedule, host environment or workload")


def read_run(folder, pins, build):
    require(not folder.is_symlink() and set(pins)==set(NAMES),"both schedule pins required")
    ledger = folder/"launches.jsonl"
    require(not ledger.is_symlink() and {p.name for p in folder.iterdir()}=={*NAMES,ledger.name},
            "unexpected launch inventory")
    raw = ledger.read_bytes()
    runs,expected = {},[]
    for name in NAMES:
        base = folder/name
        require(not base.is_symlink(),"indirect launch")
        report = clock_review.check_inputs(base,pins[name])
        require({p.name for p in base.iterdir()}=={"report.json",*report["files"]},"extra trial files")
        check_plan(report["plan"],name,build)
        bands = clock_review.review(base,pins[name])
        runs[name] = report,bands
        status = "qualified" if report["all_gates_pass"] else "withheld"
        expected.append(dict(schedule=name,status=status))
    require(raw==b"".join((json.dumps(row)+"\n").encode() for row in expected)
            and ledger.read_bytes()==raw,"incomplete or inconsistent attempt ledger")
    return runs


def plan(build, baseline, pins):
    runs = read_run(baseline,pins,build)
    return dict(schema=1,scope="synthetic_repeat",baseline_pins=pins,baseline_ledger=study.sha(baseline/"launches.jsonl"),
                schedules={k:digest(report["plan"]) for k,(report,_) in runs.items()},
                scripts={p.name:study.sha(p) for p in (Path(__file__),Path(clock_review.__file__),Path(native.__file__))},
                minimum_quiet_seconds=QUIET,repeat_count=1,transfer_qualified=False)


def launch(build, baseline, pins, root):
    root.mkdir(mode=0o700)
    try:
        lock = plan(build,baseline,pins)
        path = root/"plan.json"
        write_lock(path,lock,private=True)
        pin = study.sha(path)
        print(pin,flush=True)
        begin = time.monotonic_ns()
        time.sleep(QUIET)
        elapsed = time.monotonic_ns()-begin
        require(elapsed>=QUIET*10**9 and study.sha(path)==pin,"short interval or changed plan")
        write_lock(root/"interval.json",dict(elapsed_ns=elapsed,plan_sha256=pin),private=True)
        with (root/"stdout.log").open("xb") as out,(root/"stderr.log").open("xb") as err:
            subprocess.run([sys.executable,"-B",native.__file__,build,root/"repeat"],
                           stdout=out,stderr=err,check=True,timeout=900)
        proof = dict(schema=1,plan_sha256=pin,interval_sha256=study.sha(root/"interval.json"),
                     ledger_sha256=study.sha(root/"repeat/launches.jsonl"),
                     logs={k:study.sha(root/k) for k in ("stdout.log","stderr.log")},
                     pins={n:study.sha(root/"repeat"/n/"report.json") for n in NAMES})
        write_lock(root/"attempt.json",proof,private=True)
        print(study.sha(root/"attempt.json"))
    except Exception as error:
        write_lock(root/"failure.json",study.failure(error),private=True)
        raise


def reasons(cell):
    if "reason" in cell:
        require(cell["qualified"] is False,"invalid trial marked qualified")
        return [cell["reason"]]
    failed = []
    if cell["worst_lag_ns"]>=25000:
        failed.append("producer lag")
    for key,title in (("16","sampled overhead"),("1","full overhead")):
        if abs(cell["change_vs_off"][key])>.05:
            failed.append(title)
    require(cell["lag_budget_ns"]==25000 and cell["qualified"] is (not failed),"inconsistent gate")
    return failed


def compare(first,second):
    rows = []
    used = set()
    for name in NAMES:
        a,b = first[name][0],second[name][0]
        require(digest(a["plan"])==digest(b["plan"]) and a["files"]["reference.tsv"]==b["files"]["reference.tsv"],
                "repeat differs from original plan or reference")
        def order(report):
            return [tuple(t[k] for k in ("pair","arm","position","paced","null","stride")) for t in report["trials"]]
        require(order(a)==order(b),"trial order changed")
        for label,run in (("baseline",first),("repeat",second)):
            report,bands = run[name]
            key = report["files"]["timings.csv"]
            require(key not in used,"reused timing stream")
            used.add(key)
            for cell,gates in sorted(report["gates"].items()):
                arm,null = map(int,cell.split("/"))
                trials = [t for t in report["trials"] if t["arm"]==arm and t["null"]==null]
                failures = [dict(pair=t["pair"],stride=t["stride"],paced=t["paced"],status=t["status"])
                            for t in trials if t["status"]!="ok"]
                require(len(trials)==66 and bool(failures)==("reason" in gates),"trial census differs")
                rows.append(dict(schedule=name,launch=label,arm=arm,null=null,gate=gates,reasons=reasons(gates),
                                 trials=len(trials),failed_trials=failures,epsilon_ns=bands["epsilon_ns"]))
    require(len(rows)==16,"incomplete gate census")
    return rows


def render(rows):
    text = ["# Private hardware appendix","",
            "Synthetic development repeat on the same build and platform. The runner waited at least 60 seconds "
            "before launching. CPU exclusivity, thermal equilibrium, counter access and market transfer remain unverified.",
            "", "## Measurement gates","",
            "|Schedule|Launch|Map|Consumer|Worst p99 issue lag (ns)|Sampled change|Full change|Gate failures|",
            "|---|---|---|---|---:|---:|---:|---|"]
    for row in rows:
        g = row["gate"]
        def change(k):
            return "unavailable" if "reason" in g else format(g["change_vs_off"][k],"+.2%")
        fields = (row["schedule"],row["launch"],"AB"[row["arm"]],"null" if row["null"] else "book",
                  g.get("worst_lag_ns","unavailable"),change("16"),change("1"),", ".join(row["reasons"]) or "none")
        text.append("|"+"|".join(map(str,fields))+"|")
    text += ["","Changes are relative to median unpaced capacity with probes off. Both absolute changes must "
             "be at most 5%. The largest paced p99 issue lag must be strictly below 25,000 ns. "
             "Each row covers 66 trials including warmups. The raw records retain unsuccessful attempts. "
             "The same jobs recur across launches and cannot supply independent market dates.","",
             "## Replication status","",
             f"{sum(bool(r['reasons']) for r in rows)} of {len(rows)} cells failed one or more measurement gates. "
             "Neither schedule can qualify controlled hardware transfer here. No eligible P8-T04 market comparison "
             "or authorized second host was available. P8-T05 market replication remains deferred. "
             "No speedup or physical ranking is inferred.",""]
    return "\n".join(text)


def review(build, baseline, root, pin, output):
    output.mkdir(mode=0o700)
    try:
        files = {"plan.json","interval.json","attempt.json","repeat","stdout.log","stderr.log"}
        require({p.name for p in root.iterdir()}==files and all(not p.is_symlink() for p in root.iterdir()),
                "unexpected repeat files")
        attempt = study.load(root/"attempt.json",pin)
        lock = study.load(root/"plan.json",attempt["plan_sha256"])
        interval = study.load(root/"interval.json",attempt["interval_sha256"])
        require(interval["plan_sha256"]==attempt["plan_sha256"] and type(interval["elapsed_ns"]) is int
                and interval["elapsed_ns"]>=QUIET*10**9 and attempt["ledger_sha256"]==study.sha(root/"repeat/launches.jsonl")
                and attempt["logs"]=={k:study.sha(root/k) for k in ("stdout.log","stderr.log")},"attempt identity mismatch")
        pins = lock["baseline_pins"]
        require(digest(plan(build,baseline,pins))==digest(lock),"changed repeat lock")
        first = read_run(baseline,pins,build)
        second = read_run(root/"repeat",attempt["pins"],build)
        rows = compare(first,second)
        require(study.sha(root/"attempt.json")==pin,"attempt changed")
        paper = output/"HARDWARE.md"
        paper.write_text(render(rows))
        report = dict(schema=1,attempt_sha256=pin,scope=lock["scope"],elapsed_ns=interval["elapsed_ns"],
                      transfer_qualified=False,rows=rows,appendix_sha256=study.sha(paper))
        write_lock(output/"review.json",report,private=True)
        print(study.sha(output/"review.json"))
    except Exception as error:
        write_lock(output/"failure.json",study.failure(error),private=True)
        raise


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("launch","review"))
    for key in ("build","baseline","root"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--pins",nargs=2)
    parser.add_argument("--attempt-pin")
    parser.add_argument("--output",type=Path)
    args = parser.parse_args()
    if args.command=="launch" and args.pins and not (args.attempt_pin or args.output):
        launch(args.build,args.baseline,dict(zip(NAMES,args.pins)),args.root)
    elif args.command=="review" and args.attempt_pin and args.output and not args.pins:
        review(args.build,args.baseline,args.root,args.attempt_pin,args.output)
    else:
        parser.error("launch requires --pins ALIGNED STAGGERED. review requires --attempt-pin and --output")
