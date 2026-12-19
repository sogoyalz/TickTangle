"""Generated multi-day three-map study with a scalar replay independent of NumPy scoring."""
from argparse import Namespace
from collections import Counter
from copy import deepcopy
from datetime import date
from fractions import Fraction
import os
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

import numpy as np

from check_warsaw_quote_misses import order_rows, write_stock, DAY
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"pilot"))
import warsaw_report as paper
from warsaw_report import study, canonical, digest, write_lock, require

DAYS = [date(2017,2,d) for d in range(6,11)]
NAMES = sorted(study.source.ORDER_FILES)
# Instruments in the same group issue their bursts simultaneously. Rotate
# rivals without changing worker assignments or selecting days from results.
GROUPS = [(0,1,0,1,2),(0,0,1,1,2),(0,1,2,0,1),(0,1,1,0,2),(0,0,0,1,1)]


def generate(instrument,day,clone=None):
    template = order_rows(instrument)
    start = study.replay.window_ns(day,study.replay.WINDOW_START)
    template["time"] += start-study.replay.window_ns(DAY,study.replay.WINDOW_START)
    if clone=="empty":
        return np.concatenate([template[:5],template[-1:]])
    label = clone or day
    training = label in study.TRAIN
    index = (study.TRAIN if training else DAYS).index(label)
    group = GROUPS[0 if training else index][instrument-1]
    repeats = 2 if training else index+1
    blocks = []
    for k in range(repeats):
        burst = template[4:8].copy()
        burst["time"] += group*100000000 + k*1000000000 + (label.toordinal()%1000)*1000
        blocks.append(burst)
    return np.concatenate([template[:4],*blocks,template[-1:]])


def oracle(rows,owners,reverse,cost):
    # These generated books have one baseline, then price-changing M rows,
    # and a final deletion at the end of the window. All updates cost service.
    symbols = sorted(rows,reverse=reverse)
    jobs = sorted((int(r["time"]),symbols.index(s),i,s)
                  for s,stock in rows.items() for i,r in enumerate(stock) if i)
    own,clocks,finishes = Counter(),Counter(),{}
    for t,_,i,s in jobs:
        own[s] = max(t,own[s])+cost
        values = {}
        for method in ("hash","interference","cpu"):
            key = method,owners[method][s]
            clocks[key] = max(t,clocks[key])+cost
            values[method] = clocks[key]
        finishes[s,i] = own[s],values
    for s,stock in rows.items():
        total = Counter(jobs=len(stock)-1,window_jobs=len(stock)-4,censored=1)
        for i in range(4,len(stock)-2):
            start,due = int(stock[i]["time"]),int(stock[i+1]["time"])
            isolated,end = finishes[s,i]
            useful = max(0,due-isolated)
            total.update(eligible=1,intrinsic=int(isolated>=due),lifetime_ns=due-start,isolated_useful_ns=useful)
            for name,t in end.items():
                total[name+"_expired"] += t>=due
                total[name+"_recoverable"] += isolated<due<=t
                total[name+"_latency_ns"] += t-start
                total[name+"_added_delay_ns"] += t-isolated
                total[name+"_useful_ns"] += max(0,due-t)
                total[name+"_extra_lost_ns"] += useful-max(0,due-t)
            for a,b in (("cpu","hash"),("interference","hash"),("interference","cpu")):
                total[a+"_vs_"+b+"_rescues"] += end[a]<due<=end[b]
                total[a+"_vs_"+b+"_harms"] += end[b]<due<=end[a]
        yield s,total


def check(result,maps):
    require(len(result["effects_per_10000"])==72,"incomplete sensitivity grid")
    checked = 0
    for key,summary in result["effects_per_10000"].items():
        tie,c,w = key.split("/")
        daily = []
        for day in DAYS:
            rows = {s:generate(i,day) for i,s in enumerate(NAMES,1)}
            entry = result["sessions"][str(day)]["comparisons"][key]
            counts = Counter()
            for s,expected in oracle(rows,maps[int(w)],tie=="symbol_descending",int(c)):
                actual = entry["symbols"][s]
                require(all(actual[k]==v for k,v in expected.items()),f"scalar mismatch {day} {s} {key}")
                counts.update(expected)
                checked += 1
            require(all(entry["total"][k]==v for k,v in counts.items()),"wrong daily totals")
            daily.append(counts)
        for label,change in summary.items():
            net = [r[label+"_rescues"]-r[label+"_harms"] for r in daily]
            rates = [Fraction(10000*v,r["eligible"]) for v,r in zip(net,daily)]
            require(abs(change["equal_day"]-float(sum(rates)/5))<1e-10 and
                    change["median"]==float(sorted(rates)[2]) and
                    change["pooled"]==10000*sum(net)/sum(r["eligible"] for r in daily),"wrong daily rate")
    contrast = result["effects_per_10000"][paper.PRIMARY]["interference_vs_hash"]
    require(contrast["equal_day"]>0>contrast["pooled"],"weighting reversal lost")
    require(checked==1800,"incomplete scalar check")
    return checked


def reject(reason,fn,*args):
    try:
        fn(*args)
    except ValueError as exc:
        require(reason in str(exc),str(exc))
        return
    raise AssertionError("accepted "+reason)


def exercise(folder,exe,clone=None):
    folder.mkdir(mode=0o700)
    data = folder/"generated"
    data.mkdir()
    files = {}
    for i,s in enumerate(NAMES,1):
        sessions = {day:generate(i,day,clone if day==DAYS[2] else None) for day in study.TRAIN+DAYS}
        files[s] = i,write_stock(data,s,sessions)[1]
    args = Namespace(command="freeze",data=data,executable=exe,training_ledger=folder/"training.tsv",
                     calendar=folder/"calendar.json")
    write_lock(args.calendar,dict(schema=1,scope="warsaw_three_map",authorization_reference="generated",
        exposure_review_reference="generated",evaluation_dates=list(map(str,DAYS)),excluded_dates=[]),private=True)
    def save(key,value):
        path = folder/(key+".json")
        pin = folder/(key+".pin")
        write_lock(path,value,private=True)
        pin.write_text(value["lock_sha256"]+"\n")
        setattr(args,key,path)
        setattr(args,key+"_pin",pin)
    with patch.dict(study.source.ORDER_FILES,files):
        baseline = study.source.fit_warsaw_maps(data,study.TRAIN)
        save("baseline",baseline)
        study.replay.replay(exe,data,study.TRAIN,args.training_ledger)
        fitted = study.interference.fit(data,baseline,baseline["lock_sha256"],args.training_ledger)
        save("interference",fitted)
        plan,_,_ = study.prepare(args)
        save("precommit",plan)
        args.command = "evaluate"
        with patch.object(study.interference,"fit",side_effect=AssertionError("evaluation refit")), \
             patch.object(study.source,"fit_warsaw_maps",side_effect=AssertionError("evaluation refit")):
            frozen,days,maps = study.prepare(args)
            result = study.evaluate(args,frozen,days,maps)
            require(result["input_kind"]=="synthetic","unlabeled study")
            if clone is None:
                require(result==study.evaluate(args,*study.prepare(args)),"unrepeatable result")
                checked = check(result,maps)
            elif clone=="empty":
                require(result["effects_per_10000"] is None and
                        result["sessions"][str(DAYS[2])]["status"]=="zero_exposure" and
                        sum(d["status"]=="valid" for d in result["sessions"].values())==4,
                        "zero exposure treated as an eligible day")
                checked = 0
            else:
                require(result["effects_per_10000"] is None and
                        "repeated modeled session" in result["sessions"][str(DAYS[2])]["reason"]
                        and sum(d["status"]=="valid" for d in result["sessions"].values())==4,
                        "a duplicated date was pooled or a later date was lost")
                checked = 0
    output = folder/"evaluation.json"
    write_lock(output,result,private=True)
    params = (folder/"report",args.precommit,plan["lock_sha256"],output,result["report_sha256"])
    with patch.object(study.h5py,"File",side_effect=AssertionError("report opened source")):
        pin = paper.build(*params)
        require(pin==paper.verify(*params,pin),"report regeneration failed")
    if clone is not None:
        require(not (params[0]/"daily.csv").exists() and (params[0]/"failures.json").exists(),"leaked estimate")
    else:
        attacks(folder,params,result,pin)
    write_lock(folder/"verified.json",dict(scope="synthetic",precommit=params[2],result=params[4],
                                         report=pin,scalar_checks=checked),private=True)


def attacks(folder,params,result,pin):
    report,plan,plan_pin,src,result_pin = params
    reject("independent pin",paper.validate,plan,plan_pin,src,"0"*64)
    for name,reason in (("date","calendar"),("duplicate","identity"),("total","daily totals"),
                        ("summary","summary"),("setting","setting"),("kind","precommit")):
        altered = deepcopy(result)
        sessions = altered["sessions"]
        first,second = list(sessions.values())[:2]
        if name=="date":
            sessions.pop(str(DAYS[2]))
        elif name=="duplicate":
            second["projection_sha256"] = first["projection_sha256"]
        elif name=="total":
            first["comparisons"][paper.PRIMARY]["total"]["intrinsic"] += 1
        elif name=="setting":
            first["comparisons"].pop(paper.PRIMARY)
        elif name=="kind":
            altered["input_kind"] = "historical_model"
        else:
            altered["effects_per_10000"][paper.PRIMARY]["interference_vs_cpu"]["pooled"] += .1
        altered.pop("report_sha256")
        altered["report_sha256"] = digest(altered)
        path = folder/(name+".json")
        write_lock(path,altered,private=True)
        reject(reason,paper.validate,plan,plan_pin,path,altered["report_sha256"])
    broken = folder/"altered"
    shutil.copytree(report,broken)
    (broken/"daily.csv").write_bytes(b"")
    reject("changed report",paper.verify,broken,*params[1:],pin)


if __name__=="__main__":
    os.umask(0o077)
    exe,root = map(Path,sys.argv[1:])
    root.mkdir(mode=0o700)
    exercise(root/"study",exe)
    exercise(root/"training-copy",exe,study.TRAIN[0])
    exercise(root/"evaluation-copy",exe,DAYS[0])
    exercise(root/"zero-exposure",exe,"empty")
    print("Verified 1,800 generated instrument cells, two duplicate calendars and zero exposure")
