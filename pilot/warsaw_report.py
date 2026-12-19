"""Recheck and render the prospective Warsaw model ledger without opening HDF5 inputs."""
import argparse
import csv
from fractions import Fraction
import os
from pathlib import Path
import re
import sys
import tempfile

PLACEMENT = Path(__file__).resolve().parents[1]/"python/placement"
sys.path.insert(0,str(PLACEMENT))
import warsaw_three_map as study
from lock_maps import canonical, digest, write_lock
from warsaw_validation import require

PRIMARY = "/".join(map(str,study.PRIMARY))
HEX = re.compile("[0-9a-f]{64}")


def pinned(path,field,pin):
    require(path.is_file() and not path.is_symlink(),"expected direct input")
    obj = study.load(path)
    require(obj.pop(field)==pin==digest(obj),"incorrect independent pin")
    return obj


def validate(plan_file,plan_pin,result_file,result_pin):
    plan = pinned(plan_file,"lock_sha256",plan_pin)
    report = pinned(result_file,"report_sha256",result_pin)
    kind = "historical_model" if digest(plan["sources"])==study.REGISTERED_SOURCES else "synthetic"
    expected = dict(schema=2,scope="warsaw_three_map_precommit",input_kind=kind,
                    venue=study.source.VENUE,dataset_doi=study.source.DATASET_DOI,
                    primary_setting=study.PRIMARY,pairs=study.PAIRS,workers=study.source.WORKER_COUNTS,
                    costs_ns=study.COSTS,tie_orders=study.TIE_ORDERS,training_dates=list(map(str,study.TRAIN)),
                    window=[str(study.replay.WINDOW_START),str(study.replay.WINDOW_END)],zone=study.source.WARSAW.key,
                    code_sha256={k:study.file_digest(PLACEMENT/(k+".py")) for k in study.MODULES})
    pins = ("maps_sha256","baseline_lock_sha256","interference_lock_sha256","training_ledger_sha256","executable_sha256")
    require(set(plan)==set(expected)|set(pins)|{"calendar","runtime","sources","training_streams"}
            and all(HEX.fullmatch(plan[k]) for k in pins)
            and canonical({k:plan[k] for k in expected})==canonical(expected)
            and set(plan["sources"])==set(study.source.ORDER_FILES),"incompatible precommit")
    require(set(report)=={"schema","scope","input_kind","precommit_sha256","sessions","effects_per_10000","binding_error"}
            and type(report["schema"]) is int and report["schema"]==2 and report["scope"]=="warsaw_three_map_model"
            and report["input_kind"]==kind and report["precommit_sha256"]==plan_pin,
            "report does not match precommit")
    dates = study.calendar_dates(plan["calendar"])
    streams = plan["training_streams"]
    require(set(streams)==set(expected["training_dates"]) and len(set(streams.values()))==len(study.TRAIN)
            and all(HEX.fullmatch(v) for v in streams.values()),"invalid training identities")
    seen = set(streams.values())
    ledger_ids = set()
    sessions = report["sessions"]
    for entry in sessions.values():
        if entry["status"]=="invalid":
            require(set(entry)=={"status","reason"} and isinstance(entry["reason"],str)
                    and entry["reason"].strip(),"unexplained invalid date")
            continue
        require(set(entry)=={"status","projection_sha256","ledger_sha256","comparisons"} and
                HEX.fullmatch(entry["projection_sha256"]) and HEX.fullmatch(entry["ledger_sha256"])
                and entry["projection_sha256"] not in seen and entry["ledger_sha256"] not in ledger_ids,
                "missing or repeated evaluation identity")
        seen.add(entry["projection_sha256"])
        ledger_ids.add(entry["ledger_sha256"])
    summaries = study.paired_summary(sessions,dates)
    error = report["binding_error"]
    require(error is None or (isinstance(error,str) and error.strip()),"missing binding failure reason")
    require(canonical(report["effects_per_10000"])==canonical(None if error else summaries or None),
            "summary does not reconcile to complete calendar")
    return report


def table(path,fields,rows):
    with path.open("x",newline="",encoding="utf-8") as stream:
        w = csv.writer(stream)
        w.writerow(fields)
        w.writerows(rows)
    with path.open(newline="",encoding="utf-8") as stream:
        require(list(csv.reader(stream))==[fields]+[["" if f is None else str(f) for f in r] for r in rows],
                "incomplete table")


def render(folder,report):
    sessions = sorted(report["sessions"].items())
    kind = "Generated inputs" if report["input_kind"]=="synthetic" else "Historical model simulation"
    title = ["# Warsaw three-map replay","",kind+" · Private · Separate from the Nasdaq comparison",""]
    attempts = [[day,entry["status"],entry.get("ledger_sha256"),entry.get("projection_sha256")]
                for day,entry in sessions]
    table(folder/"calendar.csv",["date","status","ledger_sha256","projection_sha256"],attempts)
    if report["effects_per_10000"] is None:
        failures = {d:entry["reason"] for d,entry in sessions if entry["status"]=="invalid"}
        write_lock(folder/"failures.json",dict(binding=report["binding_error"],invalid=failures),private=True)
        title += ["**Effects withheld.** The complete frozen comparison did not qualify. "
                  "See the [date inventory](calendar.csv), [failure record](failures.json) and original attempt. "
                  "No dates were dropped to calculate an effect.",""]
    else:
        title += [f"All {len(sessions)} scheduled dates contributed. The primary comparison uses ascending symbol "
                  "priority at timestamp ties, two workers and an assumed 300 ns per job. Whole symbols remain "
                  "on their frozen workers at each cost. No evaluation outcome selects a placement.","",
                  "## Primary paired changes","",
                  "|Candidate vs reference|Eligible|Rescues|Harms|Equal day / 10k|Pooled / 10k|Lowest daily / 10k|",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        daily,stocks,grid = [],[],[]
        for key in study.SETTINGS:
            tie,cost,workers = key.split("/")
            settings = [tie,cost,workers]
            rows = [(d,s["comparisons"][key]) for d,s in sessions]
            for a,b in study.PAIRS:
                label = a+"_vs_"+b
                effects = []
                exposure = saves = harms = 0
                for day,row in rows:
                    r = row["total"]
                    n,x,y = r["eligible"],r[label+"_rescues"],r[label+"_harms"]
                    effects.append(Fraction(10000*(x-y),n))
                    exposure += n
                    saves += x
                    harms += y
                    daily.append([*settings,a,b,day,n,r["censored"],r["intrinsic"],r[a+"_recoverable"],
                                  r[b+"_recoverable"],x,y,x-y,float(effects[-1]),r[a+"_added_delay_ns"],
                                  r[b+"_added_delay_ns"],r[a+"_useful_ns"],r[b+"_useful_ns"]])
                    if key==PRIMARY:
                        for name,v in sorted(row["symbols"].items()):
                            stocks.append([a,b,day,name,v["eligible"],v["censored"],v["intrinsic"],
                                           v[label+"_rescues"],v[label+"_harms"],v[label+"_per_10000"]])
                equal = float(sum(effects)/len(effects))
                pooled = 10000*(saves-harms)/exposure
                low,high = float(min(effects)),float(max(effects))
                grid.append([*settings,a,b,exposure,saves,harms,saves-harms,equal,pooled,low,high,
                             sum(e>0 for e in effects),sum(e<0 for e in effects),sum(e==0 for e in effects)])
                if key==PRIMARY:
                    title.append(f"|{a} vs {b}|{exposure}|{saves}|{harms}|{equal:.6g}|{pooled:.6g}|{low:.6g}|")
        common = ["tie_order","cost_ns","workers","candidate","reference"]
        table(folder/"daily.csv",common+["date","eligible","censored","intrinsic","candidate_recoverable",
              "reference_recoverable","rescues","harms","net","per_10000","candidate_delay_ns","reference_delay_ns",
              "candidate_useful_ns","reference_useful_ns"],daily)
        table(folder/"sensitivity.csv",common+["eligible","rescues","harms","net","equal_day_per_10000","pooled_per_10000",
              "min_daily","max_daily","positive_days","negative_days","unchanged_days"],grid)
        table(folder/"instruments.csv",["candidate","reference","date","instrument","eligible","censored",
              "intrinsic","rescues","harms","per_10000"],stocks)
        title += ["","Positive values favor the candidate. A rescue avoids a reference miss. A harm creates "
                  "a miss. Finishing exactly at the next change counts as late. Net change is rescues minus harms. "
                  "Each daily rate divides by eligible versions and multiplies by 10,000. The primary mean weights "
                  "dates equally. Pooling weights each version equally.","",
                  "See [daily outcomes](daily.csv), [primary instruments](instruments.csv), [all settings](sensitivity.csv) "
                  "and the [calendar](calendar.csv). A blank instrument rate means zero exposure. Repeated workloads "
                  "across settings do not increase the sample size. These are descriptive changes only.",""]
    title += ["The report checks pinned aggregates and arithmetic. It cannot establish provider authenticity, "
              "prior exposure, authorization, precommit time, native latency or trading value. A fresh replay "
              "is required to independently verify the inputs and quote labels.",""]
    (folder/"REPORT.md").write_text("\n".join(title),encoding="utf-8")


def files(folder):
    require(not folder.is_symlink() and all(p.is_file() and not p.is_symlink() for p in folder.iterdir()),
            "indirect report output")
    return {p.name:study.file_digest(p) for p in folder.iterdir() if p.name!="manifest.json"}


def build(folder,plan,plan_pin,result,result_pin):
    folder.mkdir(mode=0o700)
    try:
        writer = study.file_digest(Path(__file__))
        report = validate(plan,plan_pin,result,result_pin)
        render(folder,report)
        body = dict(schema=1,precommit_sha256=plan_pin,report_sha256=result_pin,writer_sha256=writer,
                    complete=bool(report["effects_per_10000"]),files=files(folder))
        require(study.file_digest(Path(__file__))==writer and
                canonical(validate(plan,plan_pin,result,result_pin))==canonical(report) and files(folder)==body["files"],
                "report or inputs changed")
        write_lock(folder/"manifest.json",body,private=True)
        return study.file_digest(folder/"manifest.json")
    except Exception as exc:
        write_lock(folder/"failure.json",dict(reason=str(exc),plan=plan_pin,report=result_pin),private=True)
        raise


def verify(folder,plan,plan_pin,result,result_pin,pin):
    require(study.file_digest(folder/"manifest.json")==pin and
            study.load(folder/"manifest.json")["files"]==files(folder),"changed report")
    with tempfile.TemporaryDirectory() as tmp:
        require(build(Path(tmp)/"fresh",plan,plan_pin,result,result_pin)==pin,"independent report differs")
    return pin


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("build","verify"))
    parser.add_argument("folder",type=Path)
    for key in ("plan","result"):
        parser.add_argument("--"+key,type=Path,required=True)
        parser.add_argument("--"+key+"-pin",required=True)
    parser.add_argument("--pin")
    args = parser.parse_args()
    params = (args.folder,args.plan,args.plan_pin,args.result,args.result_pin)
    if args.command=="build" and not args.pin:
        print(build(*params))
    elif args.command=="verify" and args.pin:
        print(verify(*params,args.pin))
    else:
        parser.error("only verification requires --pin")
