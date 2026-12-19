"""Separate December 8–9 engineering screen. No Phase 7 evaluation input."""
import argparse
import csv
import gzip
from html import escape
import io
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"python/analysis"))
import study
import traffic
import traffic_review
import study_capacity as sizing
from figures import plot
from lock_maps import digest, write_lock
from receipt import validated, require

FIRST, SECOND = study.DEV[:2]


def plan():
    modules = [Path(__file__),Path(traffic.__file__),Path(traffic_review.__file__),
               Path(sizing.__file__),Path(study.__file__)]
    for name in ("receipt","baselines","lock_maps","market_baseline_lock","figures","paired"):
        modules.append(Path(sys.modules[name].__file__))
    return dict(schema=1,dates=[FIRST,SECOND],targets=traffic.TARGETS,workers=traffic.WORKER_COUNTS,
                costs=traffic.COSTS,methods=traffic.METHODS,windows=traffic.WINDOWS,
                duration=traffic.SPAN,widths=traffic.WIDTHS,seed=traffic.SEED,shifts=traffic.SHIFTS,
                code={p.name:study.sha(p) for p in modules},numpy=traffic.np.__version__)


def sample(folder, pin, day):
    sizing.check_folder(folder,True)
    record = study.load(folder/"capacity.json")
    require(record.pop("report_sha256")==pin==digest(record), "incorrect sizing pin")
    require(type(record["schema"]) is int and record["schema"]==1 and record["purpose"]=="development_sizing_only" and
            record["status"]=="measured" and record["day"]==day, "wrong pilot session or failed sizing")
    study.check_inventory(dict(schema=1,scope=record["scope"],sessions={day:record["source"]}),[day])
    revision,protocol = study.source_revision(ROOT,record["scope"])
    require(record["source_commit"]==revision and study.sha(ROOT/protocol)==study.PROTOCOL_SHA256,
            "sizing revision or protocol mismatch")
    require(record["authorized_to_evaluate"] is False and
            all(study._sha256(record[k]) for k in ("inventory_sha256","config_sha256","executable_sha256"))
            and all(type(record[k]) is int and record[k]>0 for k in ("frames","input_bytes")),
            "invalid sample provenance")
    return record


def save_csv(path, rows, fallback=()):
    with path.open("x",newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=list(rows[0]) if rows else fallback)
        writer.writeheader()
        writer.writerows(rows)


COMMON = {"assignments.json","buckets.csv.gz","demand.json","directory.json","exposure.csv",
          "headroom.csv","inventory.csv","lifetimes.csv","occupancy.json","occupancy.svg","overlap.json",
          "paired.csv","utilization.csv","removals.csv","session.json","summary.csv","targets.csv","totals.json","versions.csv.gz","witnesses.json"}


def outputs(folder, complete):
    require(not folder.is_symlink() and folder.is_dir(),"expected direct pilot directory")
    paths = list(folder.iterdir())
    require(all(p.is_file() and not p.is_symlink() and p.stat().st_nlink==1 for p in paths)
            and (folder/"manifest.json" in paths)==complete,"expected direct files")
    return {p.name:study.sha(p) for p in paths if p.name!="manifest.json"}


def check_manifest(record):
    stage = record.get("stage")
    comparison = stage=="compare"
    keys = {"schema","route","day","stage","plan","plan_sha256","sample_pin","freeze_pin","scope",
            "source","executable","environment","source_commit","status","absent","files"}
    if comparison:
        keys.add("training_totals")
    require(set(record)==keys and type(record["schema"]) is int and record["schema"]==2 and
            record["route"]=="development_pilot" and record["status"]=="complete" and
            stage in ("freeze","compare") and record["day"]==(SECOND if comparison else FIRST),
            "invalid pilot manifest")
    require(record["plan_sha256"]==digest(record["plan"])==digest(plan()), "pilot code or settings changed")
    require(study._sha256(record["sample_pin"]) and study._sha256(record["executable"]) and
            (study._sha256(record["freeze_pin"]) if comparison else record["freeze_pin"] is None),
            "invalid pilot binding")
    day = record["day"]
    study.check_inventory(dict(schema=1,scope=record["scope"],sessions={day:record["source"]}),[day])
    revision,protocol = study.source_revision(ROOT,record["scope"])
    env = record["environment"]
    require(record["source_commit"]==revision and study.sha(ROOT/protocol)==study.PROTOCOL_SHA256 and
            isinstance(env,list) and len(env)==2 and all(isinstance(x,str) and x for x in env),
            "invalid pilot provenance")
    names = COMMON | ({"decision.md","screen.json"} if comparison else {"lock.json"})
    if comparison:
        totals = record["training_totals"]
        traffic_review.check_totals(totals)
        # The decision renderer checks the exact figure set against exposure.
        names.update(set(record["files"]) & {"recoverable.svg","intrinsic.svg"})
    require(set(record["files"])==names,"incomplete pilot inventory")


def provenance(source):
    return dict(scope=source["scope"],source=source["source"],executable=source["executable_sha256"],
                environment=source["environment"],source_commit=source["source_commit"])


def compatible(previous,current):
    require(all(previous[k]==current[k] for k in ("scope","executable","environment","source_commit")),
            "incompatible inputs")
    require(all(previous["source"][k]!=current["source"][k] for k in ("sha256","stream_sha256","source_id")),
            "duplicate pilot source")


def verify(folder, pin):
    files = outputs(folder,True)
    record = study.load(folder/"manifest.json")
    require(isinstance(record,dict) and record.pop("manifest_sha256",None)==pin==digest(record),
            "invalid pilot manifest")
    require(files==record.get("files"), "pilot output changed")
    try:
        check_manifest(record)
        traffic_review.check(folder,record)
        if record["stage"]=="compare":
            with tempfile.TemporaryDirectory() as tmp:
                decision(Path(tmp),record["training_totals"],study.load(folder/"totals.json"),record["scope"],{})
                expected = outputs(Path(tmp),False)
                require(files.keys()==COMMON|expected.keys() and all(files[k]==v for k,v in expected.items()),
                        "pilot decision differs from totals")
    except (TypeError,KeyError,AttributeError,IndexError) as error:
        raise ValueError("malformed pilot manifest") from error
    require(outputs(folder,True)==files and digest(study.load(folder/"manifest.json"))==
            digest(dict(record,manifest_sha256=pin)),"pilot changed during verification")
    return record


def rebuild(folder, record, sample_folder, sample_pin, training_lock=None):
    """Reconstruct every output from pinned receipts using scalar FIFO clocks."""
    require(sample_folder is not None and sample_pin==record["sample_pin"],"matching sizing pin required")
    require((record["stage"]=="compare")==bool(training_lock),"incorrect pilot stage")
    source = sample(sample_folder,sample_pin,record["day"])
    require(all(record[k]==v for k,v in provenance(source).items()),"pilot differs from sizing provenance")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        totals,stats = analyze(sample_folder,source,root,training_lock,{},replay=traffic_review.scalar)
        if training_lock:
            decision(root,record["training_totals"],totals,source["scope"],{})
        require(outputs(root,False)==record["files"] and stats["absent"]==record["absent"],
                "pilot differs from scalar receipt replay")
    require(study.sha(sample_folder/"development.tsv")==source["file_sha256"] and
            sample(sample_folder,sample_pin,record["day"])==source and outputs(folder,True)==record["files"]
            and digest(study.load(folder/"manifest.json"))==digest(dict(record,manifest_sha256=digest(record))),
            "pilot inputs changed during reconstruction")


def load_lock(folder, pin, training, training_pin):
    previous = verify(folder,pin)
    require(previous["day"]==FIRST and previous["stage"]=="freeze", "expected first-day freeze")
    rebuild(folder,previous,training,training_pin)
    def load(name):
        return study.load(folder/name,previous["files"][name])
    lock = load("lock.json")
    require(lock["maps"]==traffic.placements(lock["features"]), "owner fit disagrees with training")
    return previous,lock,load("totals.json")


def linked(folder,pin,current,current_pin,frozen=None,freeze_pin=None,training=None,training_pin=None):
    prior = (frozen,freeze_pin,training,training_pin)
    lock = None
    if any(x is not None for x in prior):
        require(all(prior),"complete first-day bindings required")
        previous,lock,first = load_lock(*prior)
    record = verify(folder,pin)
    require(record["freeze_pin"]==freeze_pin,"wrong development freeze")
    if lock:
        compatible(previous,record)
        require(digest(first)==digest(record["training_totals"]),"wrong training outcomes")
    rebuild(folder,record,current,current_pin,lock)
    if lock:
        recheck_training(frozen,previous,training,training_pin)
    return record


def recheck_training(frozen,previous,training,training_pin):
    source = sample(training,training_pin,FIRST)
    require(outputs(frozen,True)==previous["files"] and
            digest(study.load(frozen/"manifest.json"))==digest(dict(previous,manifest_sha256=digest(previous))) and
            study.sha(training/"development.tsv")==source["file_sha256"],"training evidence changed")


def heatmap(path, grid, scope):
    peak = max((max(v) for v in grid.values() if v),default=0)
    title = "Synthetic pilot" if scope=="synthetic" else "Historical development pilot"
    with path.open("x") as f:
        print(f'<svg xmlns="http://www.w3.org/2000/svg" width="920" height="{108+32*len(grid)}" '
              'font-family="sans-serif" font-size="13">',file=f)
        print('<rect width="100%" height="100%" fill="white"/>',file=f)
        print(f'<text x="18" y="28" font-size="17">{title} · occupied 100 µs buckets per minute</text>',file=f)
        for i,label in enumerate(traffic.WINDOWS):
            print(f'<text x="{103+267*i}" y="57">{label} ET</text>',file=f)
        for i,(name,values) in enumerate(grid.items()):
            y = 69+32*i
            print(f'<text x="18" y="{y+18}">{escape(name)}</text>',file=f)
            if values is None:
                print(f'<text x="103" y="{y+18}">absent</text>',file=f)
                continue
            for j,n in enumerate(values):
                x = 103+52*j+7*(j//5)
                shade = n/max(1,peak)
                color = "white" if shade>.58 else "#102e31"
                print(f'<rect x="{x}" y="{y}" width="50" height="27" fill="#086961" opacity="{.06+.94*shade}"/>'
                      f'<text x="{x+25}" y="{y+18}" fill="{color}" text-anchor="middle">{n}</text>',file=f)
        print('</svg>',file=f)


def analyze(folder, source, output, first_lock, pins, *, replay=traffic.queues):
    inventory = Counter()
    def count(fields):
        if fields[0]=="job":
            inventory[int(fields[2]),fields[3]] += 1
    with validated(folder/"development.tsv",count) as (meta,db):
        require(meta["schema"]==5 and meta["workers"]==2 and meta["cost_ns"]==300 and
                meta["archive_sha256"]==source["source"]["sha256"] and
                meta["messages"]==source["frames"] and
                all(meta[k]==source[k] for k in ("receipt_sha256","file_sha256","jobs","eligible","censored")),
                "sizing report does not bind this receipt")
        layout = source["native_layout"]
        require(set(layout)=={"job_bytes","version_bytes","link_bytes","block_rows"} and
                all(type(v) is int and v>0 for v in layout.values()),"invalid sizing layout")
        fields = {k:source[k] for k in ("scope","config_sha256","inventory_sha256","source","executable_sha256",
                                        "source_commit","environment","input_bytes","frames")}
        fields.update(sizing.header(source["day"]))
        fields.update(sizing.receipt_fields(folder/"development.tsv",db,meta,source,layout))
        expected = sizing.report(fields,source["elapsed_ns"],source["storage_samples"],
                                 source["process_peak_rss_bytes"],source["runs"],source["reserve_bytes"])
        require(digest(expected)==digest(source),"invalid sizing report")
        names = meta["symbols"]
        require(len(names)==source["symbols"] and sum(inventory.values())==meta["jobs"], "inventory mismatch")
        if first_lock:
            require(meta["semantic_sha256"]!=first_lock["semantic_sha256"], "repeated pilot event stream")
        features,ties = traffic.features(db,meta)
        if first_lock is None:
            lock = dict(features=features,maps=traffic.placements(features),semantic_sha256=meta["semantic_sha256"])
            study.bound_json(output/"lock.json",lock,pins)
        else:
            lock = first_lock
        maps = lock["maps"]
        resolved = {}
        for w in traffic.WORKER_COUNTS:
            resolved[str(w)] = {m:{names[k]:v for k,v in owners.items()}
                                for m,owners in traffic.resolve(maps,names,w).items()}
        study.bound_json(output/"assignments.json",resolved,pins)
        study.bound_json(output/"demand.json",features,pins)
        save_csv(output/"headroom.csv",traffic.headroom(names,features,maps))
        grid = traffic.occupancy(db,names,lock["features"])
        heatmap(output/"occupancy.svg",grid,source["scope"])
        study.bound_json(output/"occupancy.json",grid,pins)
        study.bound_json(output/"overlap.json",traffic.overlap(db,names,lock["features"]),pins)
        # Use numeric daily locates in the CSV. The pinned directory maps them to exact names.
        study.bound_json(output/"directory.json",{str(k):v for k,v in names.items()},pins)
        save_csv(output/"inventory.csv",[dict(date=source["day"],locate=k,symbol=names[k],type=kind,jobs=n,inversions=0) for (k,kind),n in sorted(inventory.items())])
        with (output/"versions.csv.gz").open("xb") as dest:
            with gzip.GzipFile(filename="",mode="wb",fileobj=dest,mtime=0) as compressed:
                with io.TextIOWrapper(compressed,encoding="ascii",newline="") as text:
                    results = traffic.score(db,meta,maps,csv.writer(text),replay=replay)
        with (output/"lifetimes.csv").open("x",newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["window","lifetime_ns","frequency","cumulative","eligible"])
            writer.writerows(traffic.lifetimes(db))
        with (output/"buckets.csv.gz").open("xb") as dest:
            with gzip.GzipFile(filename="",mode="wb",fileobj=dest,mtime=0) as compressed:
                with io.TextIOWrapper(compressed,encoding="ascii",newline="") as text:
                    writer = csv.writer(text)
                    writer.writerow(["window","width_ns","bucket","locate","jobs","work_ns"])
                    writer.writerows(db.execute("""select label,width,bucket,loc,jobs,jobs*?
                        from bursts order by width,bucket,loc""",(traffic.COST_NS,)))
        removals = traffic.witness_removals(db,traffic.resolve(maps,names,2)["hash"],names,results["witnesses"])
        save_csv(output/"removals.csv",removals,traffic_review.REMOVAL_HEADER)
        top = sum(sorted(meta["job_counts"].values(),reverse=True)[:10])
        stats = dict(top_ten_job_share=top/meta["jobs"],semantic_sha256=meta["semantic_sha256"],jobs=meta["jobs"],adjacent_ties=ties,
                     tie_share=ties/(meta["jobs"]-1) if meta["jobs"]>1 else None,
                     eligible_by_second=results["eligible_by_second"],absent=results["absent"],
                     unseen=sorted(set(names.values())-set(lock["features"][str(traffic.BUCKET_NS)])))
    save_csv(output/"utilization.csv",results["utilization"])
    save_csv(output/"paired.csv",traffic_review.intervals(results["summary"]))
    save_csv(output/"summary.csv",[dict(date=source["day"],clock="exchange_ns",**row)
                                   for row in results["summary"]])
    save_csv(output/"exposure.csv",[
        dict(window=label,second=i,eligible=results["eligible_by_second"].get(str(start//10**9+i),0))
        for label,start in traffic.WINDOWS.items() for i in range(300)])
    save_csv(output/"targets.csv",results["instruments"],
             ["window","workers","method","cost","symbol","category","eligible"])
    for key in ("witnesses","totals"):
        study.bound_json(output/(key+".json"),results[key],pins)
    study.bound_json(output/"session.json",stats,pins)
    for name in COMMON-set(pins):
        pins[name] = study.sha(output/name)
    return results["totals"],stats


def decision(output, first, second, scope, pins):
    report = traffic.assess([first,second])
    study.bound_json(output/"screen.json",report,pins)
    title = "Synthetic exercise" if scope=="synthetic" else "Historical development simulation"
    with (output/"decision.md").open("x") as f:
        print("# "+title+" · two-day traffic screen\n",file=f)
        print("December 8 trains the maps. Its replay is in sample. December 9 uses frozen owners. "
              "The three five-minute windows begin at 10:00, 12:00 and 15:30 ET. "
              "All supported jobs compete from session start. Only target versions in these windows contribute. "
              "The table uses two workers and stable hash.\n",file=f)
        print("|Assumed ns|Eligible|Recoverable|Per 10,000|Candidate upper count|Floor met|",file=f)
        print("|---:|---:|---:|---:|---:|---|",file=f)
        for cost,row in report["costs"].items():
            rate = "unavailable" if row["rate"] is None else f'{row["rate"]:.6g}'
            print(f'|{cost}|{row["eligible"]}|{row["recoverable"]}|{rate}|{row["candidates"]}|{row["meets_floor"]}|',file=f)
        print("\nScreen status — "+report["status"].replace("_"," ")+". "
              "The 600 and 1,000 ns settings are overload diagnostics. Candidates bound counts only. "
              "This screen cannot promote an optimizer, qualify a service cost or authorize held-out replay.",file=f)
        print("\n[Workload and misses](summary.csv) · [Paired intervals](paired.csv) · [Worker utilization](utilization.csv) · [Targets and ETFs](targets.csv) · "
              "[Lifetime distribution](lifetimes.csv) · [Exposure by second](exposure.csv) · [Peak headroom](headroom.csv) · "
              "[Overlap and shifted controls](overlap.json) · [Occupancy](occupancy.svg)",file=f)
        print("\n[Single-rival checks](removals.csv) replay each selected busy period from idle. "
              "Each row removes one competitor while preserving every other arrival. "
              "Several removals can rescue the same quote. Do not add their saved times or rescue counts.",file=f)
        if scope=="synthetic":
            print("\nAll inputs are generated. No market conclusion is supported.",file=f)
    for key in ("recoverable","intrinsic"):
        rows = []
        for w in (2,4):
            for cost in traffic.COSTS:
                for m in traffic.METHODS:
                    a,b = (data[f"{w}/{cost}/{m}"] for data in (first,second))
                    n = a["eligible"]+b["eligible"]
                    if n:
                        rows.append((f"{w} workers · {cost} ns · {m}",10000*(a[key]+b[key])/n))
        plot(output/(key+".svg"),title+" · pooled "+key+" per 10,000",rows)
        if rows:
            pins[key+".svg"] = study.sha(output/(key+".svg"))
    pins["decision.md"] = study.sha(output/"decision.md")


def run(stage, output, folder, pin, frozen=None, freeze_pin=None, training=None, training_pin=None):
    output.mkdir(mode=0o700)
    day = FIRST if stage=="freeze" else SECOND
    settings = plan()
    body = dict(schema=2,route="development_pilot",day=day,stage=stage,plan=settings,plan_sha256=digest(settings),
                sample_pin=pin,freeze_pin=freeze_pin)
    pins = {}
    try:
        require(stage in ("freeze","compare"), "unknown stage")
        first_lock = None
        if stage=="compare":
            require(frozen and freeze_pin, "first-day freeze and independent pin required")
            previous,first_lock,first = load_lock(frozen,freeze_pin,training,training_pin)
            body["training_totals"] = first
        else:
            require(all(x is None for x in (frozen,freeze_pin,training,training_pin)), "unexpected prior freeze")
        source = sample(folder,pin,day)
        body.update(provenance(source))
        if first_lock:
            compatible(previous,body)
        totals,stats = analyze(folder,source,output,first_lock,pins)
        if first_lock:
            decision(output,first,totals,body["scope"],pins)
            recheck_training(frozen,previous,training,training_pin)
        require(study.sha(folder/"development.tsv")==source["file_sha256"] and
                sample(folder,pin,day)==source and digest(plan())==body["plan_sha256"],"inputs changed")
        files = outputs(output,False)
        require(files==pins,"pilot outputs changed before finalization")
        body.update(status="complete",absent=stats["absent"],files=files)
        check_manifest(body)
        traffic_review.check(output,body)
        require(files==outputs(output,False),"pilot changed before finalization")
    except Exception as error:
        body.update(study.failure(error))
        body["files"] = {p.name:study.sha(p) for p in output.iterdir() if p.is_file() and not p.is_symlink()}
    record = dict(body,manifest_sha256=digest(body))
    write_lock(output/"manifest.json",record,private=True)
    return record


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("freeze","compare","verify"))
    parser.add_argument("output",type=Path)
    parser.add_argument("--sample",type=Path)
    parser.add_argument("--pin",required=True)
    parser.add_argument("--frozen",type=Path)
    parser.add_argument("--freeze-pin")
    parser.add_argument("--training",type=Path,help="first-day sizing folder for comparison")
    parser.add_argument("--training-pin")
    parser.add_argument("--sample-pin",help="separately retained sizing pin for verification")
    args = parser.parse_args()
    if args.stage=="verify":
        if any(x is not None for x in (args.sample,args.sample_pin,args.frozen,args.freeze_pin,
                                       args.training,args.training_pin)):
            linked(args.output,args.pin,args.sample,args.sample_pin,args.frozen,args.freeze_pin,
                   args.training,args.training_pin)
        else:
            verify(args.output,args.pin)
            print("Ledger checked. Original receipts and training provenance require linked verification.",
                  file=sys.stderr)
        return
    if args.sample_pin is not None:
        parser.error("--sample-pin is only for verification")
    if args.sample is None:
        parser.error("--sample required")
    record = run(args.stage,args.output,args.sample,args.pin,args.frozen,args.freeze_pin,args.training,args.training_pin)
    print(record["manifest_sha256"])
    if record["status"]!="complete":
        parser.exit(1,"pilot attempt retained without a valid result\n")


if __name__=="__main__":
    main()
