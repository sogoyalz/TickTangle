"""P4-T02. Audit modeled deadline margins separately from the frozen comparison."""
import argparse
from collections import Counter
import csv
import os
from pathlib import Path
import tempfile

import clock_review
import paper_data
from paper_data import study, require, validated
from lock_maps import write_lock

PERIODS = ("early","middle","late")
BANDS = ("clear_before","near_before","equal","near_after","clear_after")
FIELDS = ("eligible","expired","intrinsic","recoverable","delay_ns","own_equal","own_near","shared_ambiguous")


def period(t):
    if t < study.OPEN+1800*10**9:
        return "early"
    return "middle" if t < study.CLOSE-1800*10**9 else "late"


def classify(own, finish, deadline, epsilon):
    """Use the nominal model for E, I and P. Bin by signed shared margin."""
    require(all(type(v) is int and v >= 0 for v in (own,finish,deadline,epsilon))
            and own<=finish, "invalid clock or dominance")
    margin = finish-deadline
    if margin==0:
        band = "equal"
    elif margin<0:
        band = "near_before" if -margin<=epsilon else "clear_before"
    else:
        band = "near_after" if margin<=epsilon else "clear_after"
    expired = int(finish>=deadline)
    intrinsic = int(own>=deadline)
    recoverable = int(own<deadline<=finish)
    require(expired==intrinsic+recoverable, "unclassified expiration")
    return band,dict(eligible=1,expired=expired,intrinsic=intrinsic,recoverable=recoverable,
                     delay_ns=finish-own,own_equal=int(own==deadline),own_near=int(abs(own-deadline)<=epsilon),
                     shared_ambiguous=int(finish-epsilon<deadline<=finish+epsilon))


def audit(db, expected, arm, epsilon):
    """Check dominance for every job. Split versions only after completed replay."""
    counters = {(p,b):Counter() for p in PERIODS for b in BANDS}
    jobs, censored = Counter(),Counter()
    for t,own,finish,version,deadline in db.execute(
            "select j.t,j.own,j.f,v.id,v.deadline from job j left join version v using(id) order by j.id"):
        require(t <= own <= finish, "job dominance failure")
        p = period(t)
        jobs[p] += 1
        if version is None:
            continue
        if deadline is None:
            censored[p] += 1
            continue
        require(t < deadline, "invalid lifetime")
        band,counts = classify(own,finish,deadline,epsilon)
        counters[p,band].update(counts)
    require(sum(jobs.values())==expected["timings"][arm]["jobs"]["wait_ns"]["n"],"wrong job exposure")
    for p in PERIODS:
        combined = Counter()
        for b in BANDS:
            row = counters[p,b]
            require(row["expired"]==row["intrinsic"]+row["recoverable"]<=row["eligible"],"band identity failed")
            combined.update(row)
        r = expected["strata"].get(p,{})
        require(censored[p]==r.get("censored",0) and
                all(combined[k]==r.get(column,0) for k,column in
                    (("eligible","eligible"),("intrinsic","intrinsic"),("expired",arm+"_expired"),
                     ("recoverable",arm+"_p"),("delay_ns",arm+"_delay_ns"))),"segment identity failed")
    return counters


def run(fit, evaluation, freeze_pin, evaluation_pin, executable, launch, clock_pin, output):
    output.mkdir(mode=0o700)
    inputs = dict(freeze=freeze_pin,evaluation=evaluation_pin,clock=clock_pin)
    try:
        training = paper_data.bound_run(fit,freeze_pin,"freeze")
        record = paper_data.bound_run(evaluation,evaluation_pin,"evaluation")
        inv = study.check_inventory(training["config"]["inventory"],study.DEV+study.TEST)
        require(inv["scope"]=="synthetic" and record["freeze_pin"]==freeze_pin
                and record["config_sha256"]==training["config_sha256"]==study.digest(study.config(executable,inv)),
                "matching generated model runs required")
        probe = clock_review.review(launch,clock_pin)
        epsilon = probe["epsilon_ns"]
        with tempfile.TemporaryDirectory() as scratch:
            report = paper_data.rebuild(fit,evaluation,training,record,Path(scratch))[0]
        rows = []
        for day in study.TEST:
            for w,c in study.SETTINGS:
                expected = report[f"{w}/{c}"]["days"][day]
                for arm in study.ARMS:
                    path = evaluation/f"{day}-{w}-{c}-{arm}.tsv"
                    with validated(path) as (meta,db):
                        require(meta["file_sha256"]==record["outputs"][path.name],"changed input")
                        counts = audit(db,expected,arm,epsilon)
                        for (p,b),row in counts.items():
                            rows.append([day,w,c,arm,p,b,epsilon,*(row[k] for k in FIELDS)])
        table = output/"classification.csv"
        header = ["day","workers","cost_ns","arm","stratum","margin_band","epsilon_ns",*FIELDS]
        with table.open("x",newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)
        with table.open(newline="") as stream:
            require(list(csv.reader(stream))==[header]+[list(map(str,r)) for r in rows],"incomplete classification")
        paper_data.bound_run(fit,freeze_pin,"freeze")
        paper_data.bound_run(evaluation,evaluation_pin,"evaluation")
        clock_review.check_inputs(launch,clock_pin)
        require(record["config_sha256"]==study.digest(study.config(executable,inv)), "study changed")
        proof = dict(schema=1,scope="synthetic_model_diagnostic",inputs=inputs,epsilon_ns=epsilon,
                     probe_gates_passed=probe["original_gates_passed"],rows=len(rows),
                     analysis={path.name:study.sha(path) for path in
                               (Path(__file__),Path(clock_review.__file__),Path(paper_data.__file__))},
                     table_sha256=study.sha(table))
        write_lock(output/"classification.json",proof,private=True)
        return study.sha(output/"classification.json")
    except Exception as exc:
        write_lock(output/"failure.json",dict(inputs=inputs,**study.failure(exc)),private=True)
        raise


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("fit","evaluation","executable","launch","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    for key in ("freeze-pin","evaluation-pin","clock-pin"):
        parser.add_argument("--"+key,required=True)
    print(run(**vars(parser.parse_args())))
