"""Measure one development session. Never opens an evaluation archive or fits a map."""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns

import study
from lock_maps import digest, write_lock
from paired import ARMS, timings
from receipt import require, validated


def workload():
    arms = len(ARMS)
    dev = len(study.DEV) + arms
    evaluation = len(study.TEST) * (1 + arms * len(study.SETTINGS))
    return dict(development_receipts=dev, evaluation_receipts=evaluation,
                total_receipts=dev+evaluation, timed_receipts=arms*(1+len(study.TEST)*len(study.SETTINGS)),
                source_checks=len(study.DEV)+len(study.TEST))


def projection(receipt_bytes, database_bytes, available_bytes, reserve_bytes, runs, multiplier):
    """Hypothetical storage on one volume. Account for the largest concurrent stage only."""
    for value in (receipt_bytes,database_bytes,runs,multiplier):
        require(type(value) is int and value > 0, "expected positive sizing input")
    for value in (available_bytes,reserve_bytes):
        require(type(value) is int and value >= 0, "invalid free space or reserve")
    retained = workload()["total_receipts"] * runs * receipt_bytes * multiplier
    # While the second replay writes a temporary copy, the first validated DB remains open.
    # During joins both DBs are open. Native scratch and temporary sorts need extra space.
    scratch = multiplier * max(database_bytes+receipt_bytes, 2*database_bytes)
    budget = retained + scratch + reserve_bytes
    return dict(size_multiplier=multiplier, retained_receipts_bytes=retained,
                modeled_temp_bytes=scratch, reserve_bytes=reserve_bytes,
                budget_bytes=budget, available_minus_budget_bytes=available_bytes-budget,
                exceeds_sampled_space=budget > available_bytes)


def sqlite_bytes(db):
    size = db.execute("pragma page_size").fetchone()[0]
    pages = db.execute("pragma page_count").fetchone()[0]
    return size * pages


def high_water():
    # getrusage uses different units on Linux and macOS. Do not sum process peaks.
    if sys.platform != "darwin" and not sys.platform.startswith("linux"):
        return None
    import resource
    units = 1 if sys.platform == "darwin" else 1024
    return {label:resource.getrusage(who).ru_maxrss * units
            for label,who in (("python",resource.RUSAGE_SELF),("children",resource.RUSAGE_CHILDREN))}


ROLES = ("output", "python", "sqlite_hint", "native")
STAGES = ("inspect", "replay", "validate", "timing_sorts", "file_digest", "source_digest")


def native_layout(exe):
    raw = subprocess.check_output([str(exe.resolve()), "--scratch-layout"], stdin=subprocess.DEVNULL)
    job, version, link, block, path = raw.split(b"\t", 4)
    require(all(x.isdigit() and int(x)>0 for x in (job,version,link,block)) and path,
            "invalid replay scratch layout")
    return dict(job_bytes=int(job), version_bytes=int(version), link_bytes=int(link),
                block_rows=int(block)), Path(os.fsdecode(path))


def scratch_bytes(db, jobs, layout):
    # Each instrument keeps its own incomplete tail in RAM. A link overwrite
    # changes the preceding block in place and never appends another record.
    blocks, = db.execute("select coalesce(sum(n / ?),0) from "
                         "(select count(*) n from version group by loc)", (layout["block_rows"],)).fetchone()
    return jobs*layout["job_bytes"] + blocks*(layout["block_rows"]*layout["version_bytes"]+layout["link_bytes"])


def volumes(output, native):
    temp = Path(tempfile.gettempdir())
    sqlite = Path(os.environ.get("SQLITE_TMPDIR") or os.environ.get("TMPDIR") or temp)
    groups = {}
    for role, path in zip(ROLES, (output, temp, sqlite, native)):
        require(path.is_dir(), "missing storage directory")
        device = path.stat().st_dev
        if device not in groups:
            groups[device] = dict(roles=[], free_bytes=shutil.disk_usage(path).free)
        groups[device]["roles"].append(role)
    return list(groups.values())


def budgets(groups, size, pages, scratch, runs, reserve, multiplier):
    require(sorted(r for g in groups for r in g["roles"]) == sorted(ROLES), "incorrect storage roles")
    for x in (size,pages,scratch,runs,multiplier):
        require(type(x) is int and x>0, "invalid sizing input")
    require(type(reserve) is int and reserve>=0, "invalid reserve")
    rows = []
    for group in groups:
        roles, free = group["roles"], group["free_bytes"]
        require(set(group)=={"roles","free_bytes"} and isinstance(roles,list) and roles and
                type(free) is int and free>=0, "invalid volume sample")
        retained = workload()["total_receipts"]*runs*size if "output" in roles else 0
        db = pages if "sqlite_hint" in roles else 0
        replay = db + (size if "python" in roles else 0) + (scratch if "native" in roles else 0)
        join = 2*db
        budget = multiplier*(retained+max(replay,join))+reserve
        rows.append(dict(roles=roles, retained_bytes=multiplier*retained, replay_temp_bytes=multiplier*replay,
                         join_temp_bytes=multiplier*join, reserve_bytes=reserve, budget_bytes=budget,
                         available_minus_budget_bytes=free-budget, exceeds_sampled_space=budget>free))
    return dict(size_multiplier=multiplier, volumes=rows,
                any_deficit=any(row["exceeds_sampled_space"] for row in rows))


def command_estimates(elapsed, runs):
    """Count the minimum receipt work in the documented linked CLI sequence."""
    work = workload()
    dev, total = work["development_receipts"], work["total_receipts"]
    timed = work["timed_receipts"]
    def review(n, t):
        return n*(elapsed["validate"]+elapsed["file_digest"])+t*elapsed["timing_sorts"]
    creation = work["source_checks"]*(elapsed["inspect"]+elapsed["source_digest"])+total*elapsed["replay"]+review(total,timed)
    # evaluate verifies the freeze, then rechecks its file inventory before using the lock.
    extra = 2*review(dev,len(ARMS))+dev*elapsed["file_digest"]+2*review(total,timed)
    return dict(sampled_stage_projection_ns=runs*creation, linked_review_projection_ns=runs*extra,
                linked_sequence_projection_ns=runs*(creation+extra),
                additional_passes=dict(receipt_validations=2*(dev+total), file_hashes=3*dev+2*total,
                                       timing_summaries=2*(len(ARMS)+timed)))


def check_folder(output, complete):
    names = {"development.tsv"} | ({"capacity.json"} if complete else set())
    files = list(output.iterdir())
    require(not output.is_symlink() and {p.name for p in files}==names and
            all(not p.is_symlink() and p.is_file() and p.stat().st_nlink==1 for p in files),
            "unexpected sizing files or links")


def inputs(exe, inventory_path, day):
    require(day in study.DEV, "only frozen development dates may be sized")
    require(not inventory_path.is_symlink() and inventory_path.is_file(), "expected direct inventory")
    pin = study.sha(inventory_path)
    obj = study.load(inventory_path,pin)
    single = isinstance(obj,dict) and isinstance(obj.get("sessions"),dict) and set(obj["sessions"])=={day}
    inventory = study.check_inventory(obj,[day] if single else study.DEV+study.TEST)
    spec = inventory["sessions"][day]
    path = inventory_path.parent/spec["file"]
    require(not path.is_symlink(), "sizing requires a direct archive path")
    cfg = study.config(exe,inventory)
    fields = dict(scope=inventory["scope"], config_sha256=digest(cfg), inventory_sha256=pin, source=spec,
                  executable_sha256=cfg["executable_sha256"], source_commit=cfg["source_commit"],
                  environment=cfg["environment"])
    return path, fields


def receipt_fields(receipt, db, meta, fields, layout):
    require(meta["archive_sha256"] == fields["source"]["sha256"] and meta["messages"] == fields["frames"]
            and meta["schema"] == 5 and meta["cost_ns"] == 300 and meta["workers"] == 2
            and meta["jobs"] > 0, "sizing receipt disagrees with input")
    return dict(receipt_bytes=receipt.stat().st_size, database_bytes=sqlite_bytes(db), jobs=meta["jobs"],
                symbols=len(meta["symbols"]), eligible=meta["eligible"], censored=meta["censored"],
                file_sha256=meta["file_sha256"], receipt_sha256=meta["receipt_sha256"],
                native_layout=layout, native_scratch_bytes=scratch_bytes(db,meta["jobs"],layout))


def finalize(exe, inventory_path, day, path, fields, receipt, complete):
    check_folder(receipt.parent,complete)
    start = perf_counter_ns()
    require(study.sha(receipt)==fields["file_sha256"], "sizing output changed")
    middle = perf_counter_ns()
    require(not path.is_symlink() and study.sha(path)==fields["source"]["sha256"], "sizing archive changed")
    end = perf_counter_ns()
    _, current = inputs(exe,inventory_path,day)
    require(all(digest(fields[k])==digest(v) for k,v in current.items()), "sizing inventory or configuration changed")
    return middle-start, end-middle


def report(fields, elapsed, groups, peaks, runs, reserve):
    require(set(elapsed)==set(STAGES) and all(type(x) is int and x>=0 for x in elapsed.values()),
            "invalid sizing durations")
    require(peaks is None or (set(peaks)=={"python","children"} and
            all(type(x) is int and x>=0 for x in peaks.values())), "invalid memory observations")
    size, pages, scratch = (fields[k] for k in ("receipt_bytes","database_bytes","native_scratch_bytes"))
    scenarios = [budgets(groups,size,pages,scratch,runs,reserve,m) for m in (1,2,4)]
    shared, = [g for g in groups if "output" in g["roles"]]
    free = shared["free_bytes"]
    return dict(fields, status="measured", runs=runs, reserve_bytes=reserve, elapsed_ns=elapsed,
                process_peak_rss_bytes=peaks, free_after_sample_bytes=free,
                python_temp_same_volume="python" in shared["roles"],
                sqlite_temp_hint_same_volume="sqlite_hint" in shared["roles"],
                scenarios=[projection(size,pages,free,reserve,runs,m) for m in (1,2,4)],
                storage_samples=groups, volume_scenarios=scenarios, **command_estimates(elapsed,runs),
                limitations=["One development sample. No feasibility decision. Inputs assumed resident.",
                             "Use volume_scenarios. Legacy scenarios assume one volume and omit native storage.",
                             "Logical sizes only. SQLite location is a hint. Devices may share a storage pool.",
                             "Allow for sorts, spill, quotas, maps, reports and other files separately.",
                             "Times omit fitting, joins, diagnostics, rendering and independent reproduction."])


def header(day):
    return dict(schema=1, purpose="development_sizing_only", day=day, workload=workload(),
                authorized_to_evaluate=False)


def capacity(exe, inventory_path, day, output, *, runs=1, reserve_bytes=0):
    output.mkdir(mode=0o700)
    elapsed = {}
    info = header(day)
    stage = "inputs"
    try:
        require(type(runs) is int and runs > 0 and type(reserve_bytes) is int and reserve_bytes >= 0,
                "invalid run count or reserve")
        path, fields = inputs(exe, inventory_path, day)
        info.update(fields)
        stage = "inspect"
        start = perf_counter_ns()
        inspected = study.inspect_source(path,info["source"],info["scope"]=="nasdaq_v1")
        elapsed[stage] = perf_counter_ns()-start
        info.update(input_bytes=inspected["bytes"], frames=inspected["frames"])
        stage = "layout"
        layout, native = native_layout(exe)
        stage = "replay"
        receipt = output/"development.tsv"
        start = perf_counter_ns()
        study.receipt(exe,path,receipt)
        elapsed[stage] = perf_counter_ns()-start
        stage = "validate"
        start = perf_counter_ns()
        with validated(receipt) as (meta,db):
            info.update(receipt_fields(receipt,db,meta,info,layout))
            elapsed[stage] = perf_counter_ns()-start
            stage = "timing_sorts"
            start = perf_counter_ns()
            support = timings(db)
            require(support["jobs"]["wait_ns"]["n"] == meta["jobs"] and
                    support["barriers"]["wait_ns"]["n"] == meta["eligible"], "timing counts disagree")
            elapsed[stage] = perf_counter_ns()-start
        stage = "finalize"
        groups = volumes(output,native)
        elapsed["file_digest"], elapsed["source_digest"] = finalize(
            exe,inventory_path,day,path,info,receipt,False)
        info = report(info,elapsed,groups,high_water(),runs,reserve_bytes)
    except Exception as error:
        info.update(study.failure(error), failed_stage=stage, runs=runs, reserve_bytes=reserve_bytes, elapsed_ns=elapsed)
    result = dict(info, report_sha256=digest(info))
    write_lock(output/"capacity.json",result,private=True)
    return result


def verify(exe, inventory_path, day, output, pin, runs, reserve):
    """Recompute derived fields. Historical host observations need the original external pin."""
    check_folder(output,True)
    record = study.load(output/"capacity.json")
    require(record.pop("report_sha256")==pin==digest(record), "incorrect sizing pin")
    require(record["status"]=="measured" and record["day"]==day, "wrong session or failed sizing")
    path, fields = inputs(exe,inventory_path,day)
    require(fields["inventory_sha256"]==record["inventory_sha256"] and
            fields["config_sha256"]==record["config_sha256"], "incompatible sizing configuration")
    inspected = study.inspect_source(path,fields["source"],fields["scope"]=="nasdaq_v1")
    fields.update(header(day),input_bytes=inspected["bytes"],frames=inspected["frames"])
    layout, _ = native_layout(exe)
    receipt = output/"development.tsv"
    with validated(receipt) as (meta,db):
        fields.update(receipt_fields(receipt,db,meta,fields,layout))
    expected = report(fields,record["elapsed_ns"],record["storage_samples"],record["process_peak_rss_bytes"],
                      runs,reserve)
    require(digest(expected)==pin, "sizing report disagrees with sample or settings")
    # Regenerate the stream into a digest sink, without replacing the evidence.
    checksum = hashlib.sha256()
    class Sink:
        def write(self, data):
            checksum.update(data)
            return len(data)
    study.write_receipt(exe,path,300,2,Sink())
    require(checksum.hexdigest()==fields["file_sha256"], "receipt differs from fresh replay")
    finalize(exe,inventory_path,day,path,fields,receipt,True)
    require(digest(study.load(output/"capacity.json"))==digest(dict(record,report_sha256=pin)),
            "sizing report changed")
    return pin


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--executable",type=Path,required=True)
    parser.add_argument("--inventory",type=Path,required=True)
    parser.add_argument("--day",choices=study.DEV,default=study.DEV[0])
    parser.add_argument("--runs",type=int,default=1)
    parser.add_argument("--reserve-bytes",type=int,default=0)
    parser.add_argument("--verify-pin",help="verify a completed sample against its independently retained pin")
    args = parser.parse_args()
    if args.verify_pin is not None:
        try:
            print(verify(args.executable,args.inventory,args.day,args.output,args.verify_pin,args.runs,args.reserve_bytes))
        except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError, subprocess.SubprocessError) as error:
            parser.exit(1,f"sizing verification failed: {error}\n")
        return
    result = capacity(args.executable,args.inventory,args.day,args.output,
                      runs=args.runs,reserve_bytes=args.reserve_bytes)
    print(result["report_sha256"])
    if result["status"] != "measured":
        parser.exit(1,"sizing failed, see the private capacity.json record\n")


if __name__ == "__main__":
    main()
