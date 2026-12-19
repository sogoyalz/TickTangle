"""Project storage in a proposed study directory from pinned development measurements."""
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"python/analysis"))
import study
import study_capacity as sizing
from lock_maps import digest, write_lock
from receipt import require


SIZES = ("receipt_bytes","database_bytes","native_scratch_bytes")


def estimate(samples, groups, runs, reserve, multiplier):
    """Combine component maxima before projecting either concurrent stage."""
    require(samples and set(samples)<=set(study.DEV), "expected development samples")
    peaks = {}
    for key in SIZES:
        require(all(type(row[key]) is int and row[key]>0 for row in samples.values()), "invalid byte count")
        peak = max(row[key] for row in samples.values())
        peaks[key] = dict(bytes=peak, days=sorted(day for day,row in samples.items() if row[key]==peak))
    values = [peaks[key]["bytes"] for key in SIZES]
    scenario = sizing.budgets(groups,*values,runs,reserve,multiplier)
    for group,row in zip(groups,scenario["volumes"]):
        unit = (row["budget_bytes"]-reserve)//multiplier
        row["sampled_free_bytes"] = group["free_bytes"]
        row["whole_multiples_after_reserve"] = max(0,group["free_bytes"]-reserve)//unit
    lowest = min(row["whole_multiples_after_reserve"] for row in scenario["volumes"])
    return dict(component_maxima=peaks, scenario=scenario, whole_multiples_after_reserve=lowest,
                limiting_role_groups=[row["roles"] for row in scenario["volumes"]
                                      if row["whole_multiples_after_reserve"]==lowest],
                unsampled_development_days=sorted(set(study.DEV)-set(samples)))


def plan(output, exe, inventory, entries, runs, reserve, multiplier):
    output.mkdir(mode=0o700)
    attempts = []
    result = dict(schema=1,purpose="development_storage_scenario",authorized_to_evaluate=False,
                  runs=runs,reserve_bytes=reserve,multiplier=multiplier,attempts=attempts,
                  planner_sha256=study.sha(Path(__file__)))
    try:
        days = [d for d,_,_ in entries]
        require(days and len(set(days))==len(days) and set(days)<=set(study.DEV),
                "expected unique development dates")
        require(all(type(n) is int and n>0 for n in (runs,multiplier)) and type(reserve) is int
                and reserve>=0, "invalid plan settings")
        samples = {}
        for day,folder,pin in entries:
            row = dict(day=day,report_sha256=pin)
            attempts.append(row)
            try:
                sizing.check_folder(folder,True)
                data = study.load(folder/"capacity.json")
                require(data.pop("report_sha256")==pin==digest(data), "wrong sample pin")
                sizing.verify(exe,inventory,day,folder,pin,data["runs"],data["reserve_bytes"])
                samples[day] = data
                row.update(status="verified",sizes={k:data[k] for k in SIZES})
            except Exception as error:
                row.update(study.failure(error))
        if len(samples)!=len(days):
            result.update(status="infrastructure_failure" if any(a["status"]=="infrastructure_failure"
                          for a in attempts) else "invalid",reason="incomplete sample verification")
        else:
            _,native = sizing.native_layout(exe)
            groups = sizing.volumes(output,native)
            first = samples[days[0]]
            require(all(row["config_sha256"]==first["config_sha256"] and
                        row["inventory_sha256"]==first["inventory_sha256"] for row in samples.values()),
                    "incompatible development samples")
            obj = study.load(inventory,first["inventory_sha256"])
            require(digest(study.config(exe,obj))==first["config_sha256"], "changed study configuration")
            study.check_sources(inventory.parent,dict(inventory=obj),days,(inventory,first["inventory_sha256"]))
            for day,folder,pin in entries:
                sizing.check_folder(folder,True)
                require(study.sha(folder/"development.tsv")==samples[day]["file_sha256"] and
                        digest(study.load(folder/"capacity.json"))==digest(dict(samples[day],report_sha256=pin)),
                        "sample changed during planning")
            result.update(status="projected",scope=first["scope"],config_sha256=first["config_sha256"],
                          inventory_sha256=first["inventory_sha256"],storage_samples=groups,
                          projection=estimate(samples,groups,runs,reserve,multiplier),
                          assumptions=["Resident inputs and sequential runs. Logical storage per device.",
                                       "Only the named development samples were used. Larger days remain possible.",
                                       "Allow separately for temporary sorts, reports, quotas and shared pools."])
    except Exception as error:
        result.update(study.failure(error))
    result["plan_sha256"] = digest(result)
    write_lock(output/"storage.json",result,private=True)
    return result


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path,help="fresh folder on the intended study volume")
    parser.add_argument("--executable",type=Path,required=True)
    parser.add_argument("--inventory",type=Path,required=True)
    parser.add_argument("--sample",action="append",nargs=3,metavar=("DAY","FOLDER","PIN"),required=True)
    parser.add_argument("--runs",type=int,required=True)
    parser.add_argument("--reserve-bytes",type=int,required=True)
    parser.add_argument("--multiplier",type=int,required=True,help="explicit positive integer workload scenario")
    args = parser.parse_args()
    entries = [(day,Path(folder),pin) for day,folder,pin in args.sample]
    record = plan(args.output,args.executable,args.inventory,entries,args.runs,args.reserve_bytes,args.multiplier)
    print(record["plan_sha256"])
    if record["status"]!="projected":
        parser.exit(1,"incomplete plan, see the retained storage.json\n")
    if record["projection"]["scenario"]["any_deficit"]:
        parser.exit(2,"modeled storage shortfall, see storage.json\n")


if __name__=="__main__":
    main()
