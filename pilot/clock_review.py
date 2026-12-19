"""Revalidate a pinned synthetic native launch and bound clock-sensitive transitions."""
import argparse
import csv
import gzip
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"python/analysis"))
import study
import native_experiment as native
from lock_maps import digest, write_lock
from receipt import require, validated


def interval(margins, epsilon):
    """Expiry at equality. At +epsilon even the earliest finish still expires."""
    require(type(epsilon) is int and epsilon >= 0, "invalid clock uncertainty")
    require(all(type(delta) is int for delta in margins.values()), "invalid timing margin")
    return tuple({i for i,d in margins.items() if d >= offset} for offset in (epsilon,0,-epsilon))


def transitions(left, right, epsilon):
    require(left and left.keys()==right.keys(), "unmatched barrier IDs")
    a,x,b = interval(left,epsilon)
    c,y,d = interval(right,epsilon)
    def limits(low,actual,high):
        require(low <= actual <= high, "invalid sensitivity interval")
        return [low,actual,high]
    return dict(eligible=len(left), expired_a=limits(len(a),len(x),len(b)),
                expired_b=limits(len(c),len(y),len(d)),
                rescues=limits(len(a-d),len(x-y),len(b-c)),
                harms=limits(len(c-b),len(y-x),len(d-a)),
                net=limits(len(a)-len(d),len(x)-len(y),len(b)-len(c)),
                near_a=sum(abs(v)<=epsilon for v in left.values()),
                near_b=sum(abs(v)<=epsilon for v in right.values()),
                ambiguous_either=len((b-a)|(d-c)))


def check_inputs(folder, pin):
    require(type(pin) is str and len(pin)==64 and not (folder/"report.json").is_symlink(),
            "independent native report digest required")
    report = study.load(folder/"report.json",pin)
    expected = {"plan.json","clock.tsv","clock.tsv.err","timings.csv","timings.csv.err",
                "reference.tsv","synthetic.gz"}
    require(set(report["files"])==expected and all((folder/name).is_file() and
            not (folder/name).is_symlink() and study.sha(folder/name)==report["files"][name]
            for name in expected), "native launch files changed")
    return report


def prepare(folder, report):
    plan = study.load(folder/"plan.json")
    require(type(plan["pairs"]) is int and type(plan["capacity"]) is int and plan["capacity"]>0
            and type(plan["schema"]) is int and digest(plan)==digest(report["plan"]) and plan["scope"]=="synthetic_development" and
            plan["schema"]==1 and type(plan["staggered"]) is bool and plan["seed"]==1729 and
            plan["probe_strides"]==list(native.STRIDES) and plan["owners"]==list(map(list,native.OWNERS)) and
            plan["model_cost_ns"]==300 and plan["lag_budget_ns"]==native.BURST//10 and
            plan["max_bias"]==.05 and plan["first_arms"]==native.order_for(plan["pairs"]) and
            plan["inputs"]["native_experiment.py"]==study.sha(Path(native.__file__)) and
            plan["inputs"]["synthetic.gz"]==report["files"]["synthetic.gz"], "unsupported native plan")
    expected = gzip.decompress(native.fixture(plan["staggered"]))
    with gzip.open(folder/"synthetic.gz") as stream:
        require(stream.read(len(expected)+1)==expected, "different synthetic workload")
    with validated(folder/"reference.tsv") as (meta,db):
        require(meta["archive_sha256"]==plan["inputs"]["synthetic.gz"] and meta["cost_ns"]==300
                and meta["workers"]==2 and meta["schema"]==5,"incorrect reference")
        jobs = list(db.execute("select id,loc,t from job where t>=? and t<? order by id",
                               (native.BEGIN-8*native.BURST,native.END)))
        labels = dict(db.execute("select id,deadline from version where t>=? and t<?",
                                 (native.BEGIN,native.END)))
        require(len(jobs)==6048 and len(labels)==256 and all(labels.values()),"bad reference population")
    with (folder/"clock.tsv").open() as f:
        rows = list(csv.reader(f,delimiter="\t",strict=True))
    require(len(rows)==len(native.CLOCK_KEYS) and all(len(row)==2 for row in rows),"bad clock fields")
    clock = {key:int(value) for key,value in rows}
    require(set(clock)==native.CLOCK_KEYS and clock==report["clock"] and min(clock.values())>=0 and
            clock["samples"]>0 and clock["min_positive_step_ns"]>0 and clock["backward_reads"]==0
            and clock["cross_thread_violations"]==0 and clock["median_read_pair_ns"]<=clock["p99_read_pair_ns"],
            "unusable timing probe")
    epsilon = max(clock["min_positive_step_ns"],clock["p99_read_pair_ns"])
    require(epsilon==report["epsilon_ns"],"changed clock band")
    return plan["pairs"],jobs,labels,epsilon


def read_trial(header, rows, jobs, labels, epsilon):
    # Capture only rows consumed by the validating parser. Never read past its boundary.
    observed = []
    def record():
        for row in rows:
            observed.append(row)
            yield row
    trial = native.trial(header,record(),jobs,labels,epsilon)
    if trial["eligible"] is None:
        return trial,None
    margins = {}
    for row in observed:
        key = int(row[2])
        if key in labels:
            require(key not in margins,"repeated scored barrier")
            margins[key] = jobs[0][2]+int(row[8])-labels[key]
    require(margins.keys()==labels.keys() and [k for k,d in margins.items() if d>=0]==trial["expired_ids"]
            and sum(abs(d)<=epsilon for d in margins.values())==trial["near_deadline"],"clock join mismatch")
    return trial,margins


def review(folder,pin):
    report = check_inputs(folder,pin)
    pairs,jobs,labels,epsilon = prepare(folder,report)
    trials,windows = [],{}
    with (folder/"timings.csv").open(newline="") as f:
        rows = csv.reader(f,strict=True)
        for header in rows:
            trial,margins = read_trial(header,rows,jobs,labels,epsilon)
            trials.append(trial)
            if margins is not None:
                windows[trial["pair"],trial["arm"]] = margins
    gates = native.summarize(trials,pairs)
    paired = native.paired_diagnostics(trials,pairs,labels)
    require(digest(trials)==digest(report["trials"]) and digest(gates)==digest(report["gates"]) and
            digest(paired)==digest(report["exploratory_pairs"]) and
            report["all_gates_pass"] is all(g["qualified"] for g in gates.values()), "native report disagrees with raw replay")
    comparisons = []
    for row in paired:
        if "invalid" in row:
            comparisons.append(row)
            continue
        pair = row["pair"]
        bounds = transitions(windows[pair,0],windows[pair,1],epsilon)
        require(all(bounds[k][1]==row[k] for k in ("rescues","harms","net")), "paired transition mismatch")
        comparisons.append(dict(pair=pair,**bounds))
    require(check_inputs(folder,pin)==report, "launch changed during analysis")
    return dict(schema=1,scope="synthetic_clock_diagnostic",report_sha256=pin,
                analysis_sha256=study.sha(Path(__file__)),epsilon_ns=epsilon,
                order=["minimum","observed","maximum"],trials=len(trials),
                original_gates_passed=report["all_gates_pass"],comparisons=comparisons)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launch",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--pin",required=True)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700)
    try:
        result = review(args.launch,args.pin)
    except Exception as error:
        write_lock(args.output/"failure.json",dict(report_sha256=args.pin,**study.failure(error)),private=True)
        raise
    path = args.output/"bands.json"
    write_lock(path,result,private=True)
    print(study.sha(path))


if __name__=="__main__":
    main()
