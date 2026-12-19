"""Reconstruct a complete Phase 7 manuscript from pinned receipts, without archive access."""
import csv
from collections import Counter
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"python/analysis"))
import study
import study_report
from lock_maps import digest
from market_baseline_lock import _fit_development, _resolve_phase7
from paired import ARMS, OPEN, CLOSE
from receipt import require, validated


def bound_run(path, pin, kind):
    require(path.is_dir() and not path.is_symlink() and
            all(p.is_file() and not p.is_symlink() for p in path.iterdir()), "expected direct study files")
    record = study.verify_files(path, pin)
    require(record["kind"] == kind and record["valid"] is True, "complete pinned run required")
    return record


def directory(path, record, day, seen, files, census, inspect=None):
    spec = record["config"]["inventory"]["sessions"][day]
    stats = record["attempts"][day]
    source = path/(day+".tsv")
    with validated(source) as (meta, db):
        require(meta["schema"] == 5 and meta["workers"] == 2 and meta["cost_ns"] == 300
                and meta["archive_sha256"] == spec["sha256"] and stats["status"] == "valid"
                and stats["frames"] == meta["messages"] and stats["receipt_bytes"] == source.stat().st_size
                and all(meta[k] == stats[k] for k in ("receipt_sha256","semantic_sha256","ledger_sha256")),
                "directory or attempt identity mismatch")
        require(meta["semantic_sha256"] not in seen, "duplicate projected stream")
        seen.add(meta["semantic_sha256"])
        files[source.name] = meta["file_sha256"]
        if record["config"]["inventory"]["scope"] == "nasdaq_v1":
            require(stats["markers"] == [["Q",OPEN],["M",CLOSE]], "unverified market hours")
        ties = db.execute("select count(*) from (select t,lag(t) over(order by id) prev from job) where t=prev").fetchone()[0]
        census.append(dict(day=day,phase=record["kind"],frames=meta["messages"],symbols=len(meta["symbols"]),
                           jobs=meta["jobs"],adjacent_job_ties=ties,eligible=meta["eligible"],censored=meta["censored"],
                           archive_sha256=meta["archive_sha256"],stream_sha256=spec["stream_sha256"],
                           receipt_sha256=meta["receipt_sha256"],ledger_sha256=meta["ledger_sha256"]))
        if inspect:
            inspect(meta,db)
        return meta


def inspect_primary(day, lock, meta, db, expected, writer, utilization, witnesses):
    """One extra recurrence on the directory jobs, independent of mapped arm clocks."""
    cumulative = 0
    for ns,n in db.execute("""select deadline-t,count(*) from version where deadline is not null
                              group by deadline-t order by deadline-t"""):
        cumulative += n
        writer.writerow([day,ns,n,cumulative,meta["eligible"]])
    require(cumulative == meta["eligible"] > 0, "lifetime census mismatch")
    owners = {}
    for arm in ARMS:
        resolved = _resolve_phase7(lock,lock["lock_sha256"],arm,2,lambda:meta,date.fromisoformat(day))
        owners[arm] = {loc:resolved["owners"][s] for loc,s in meta["symbols"].items()}
    clocks, counts, work, jobs = Counter(), Counter(), Counter(), Counter()
    for key,loc,t,own,deadline in db.execute("""
            select j.id,j.loc,j.t,j.own,v.deadline from job j
            left join version v on v.id=j.id order by j.id"""):
        ends = {}
        for arm in ARMS:
            lane = arm,owners[arm][loc]
            start = max(t,clocks[lane])
            clocks[lane] = ends[arm] = start+300
            jobs[lane] += 1
            work[lane] += max(0,min(start+300,CLOSE)-max(start,OPEN))
        if deadline is None:
            continue
        h,c = ends["hash"],ends["cpu"]
        require(own <= min(h,c), "dedicated clock exceeds mapped finish")
        counts["eligible"] += 1
        counts["intrinsic"] += own >= deadline
        counts["hash_p"] += own < deadline <= h
        counts["cpu_p"] += own < deadline <= c
        change = "rescues" if c < deadline <= h else "harms" if h < deadline <= c else None
        if change:
            counts[change] += 1
            witnesses.setdefault(change,dict(day=day,ordinal=key,locate=loc,arrival_ns=t,
                                           own_ns=own,hash_ns=h,cpu_ns=c,deadline_ns=deadline))
    require(all(counts[k] == expected[k] for k in
                ("eligible","intrinsic","hash_p","cpu_p","rescues","harms")), "scalar primary mismatch")
    for arm in ARMS:
        for worker in range(2):
            busy = work[arm,worker]
            require(busy <= CLOSE-OPEN, "impossible service occupancy")
            utilization.append(dict(day=day,arm=arm,worker=worker,full_session_jobs=jobs[arm,worker],
                                    regular_busy_ns=busy,window_ns=CLOSE-OPEN,
                                    regular_busy_fraction=busy/(CLOSE-OPEN)))


def check_json(folder, name, record, value, files):
    pin = record["outputs"][name]
    require(digest(study.load(folder/name,pin))==digest(value), "reconstructed "+name+" differs")
    files[name] = pin


def rebuild(fit, run, training, evaluation, destination):
    """Read seven development and 57 evaluation TSVs. Accept only exact reconciliations."""
    market = training["config"]["inventory"]["scope"] == "nasdaq_v1"
    seen, files, census = set(), {}, []
    require(set(training["attempts"]) == set(study.DEV), "extra or missing training attempts")
    sources = {date.fromisoformat(day):directory(fit,training,day,seen,files,census) for day in study.DEV}
    lock = _fit_development(sources)
    check_json(fit,"owners.json",training,lock,files)
    check_json(fit,"costs.json",training,dict.fromkeys("AFECXDU",300),files)
    smoke = study.development_join(fit,lock,sources[max(sources)],market,files)
    check_json(fit,"development-smoke.json",training,smoke,files)
    require(files==training["outputs"], "unreconciled training files")
    report = study.load(run/"paired.json",evaluation["outputs"]["paired.json"])
    study_report.validate(report,evaluation,study.TEST,study.SETTINGS)
    expected = set(study.TEST) | {day+"/"+key for day in study.TEST for key in report}
    require(set(evaluation["attempts"])==expected, "unexpected evaluation attempts")
    files = {"paired.json":evaluation["outputs"]["paired.json"]}
    utilization, witnesses = [], {}
    with (destination/"lifetimes.csv").open("x",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["day","lifetime_ns","frequency","cumulative","eligible"])
        for day in study.TEST:
            def inspect(meta,db):
                inspect_primary(day,lock,meta,db,report["2/300"]["days"][day]["total"],
                                writer,utilization,witnesses)
            ref = directory(run,evaluation,day,seen,files,census,inspect)
            for w,c in study.SETTINGS:
                key = f"{w}/{c}"
                actual = study.reconcile_pair(run,lock,day,files,w,c,ref,market)
                require(digest(actual)==digest(report[key]["days"][day]), "unreconciled paired cell "+day+"/"+key)
    require(files==evaluation["outputs"], "unreconciled evaluation files")
    for name,rows in (("sessions",census),("utilization",utilization)):
        study_report.table(destination,name+".csv",list(rows[0]),(row.values() for row in rows))
    fields = ["day","ordinal","locate","arrival_ns","own_ns","hash_ns","cpu_ns","deadline_ns"]
    study_report.table(destination,"witnesses.csv",["transition",*fields],
                       ([label,*(row[k] for k in fields)] for label,row in witnesses.items()))
    return report, census, utilization, witnesses
