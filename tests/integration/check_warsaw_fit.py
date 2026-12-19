"""Independent exhaustive reference for the generated Warsaw training calendar only."""
from collections import Counter
from copy import deepcopy
from datetime import date
import hashlib
from itertools import combinations_with_replacement, product
import os
from pathlib import Path
import sys

from check_warsaw_study import generate, study, require, digest, write_lock

SYMBOLS = ("KGHM","PEKAO","PKNORLEN","PKOBP","PZU")
TRAIN = tuple(date(2017,1,i) for i in range(9,14))
COSTS = (300,1000,2000,4000,8000,16000,32000,64000,128000,256000,512000,1024000)


def partitions(workers):
    # Enumerate every labelled assignment, then erase worker permutations.
    def normalize(labels):
        return tuple(sorted(tuple(s for s,w in zip(SYMBOLS,labels) if w==lane) for lane in range(workers)))
    return sorted({normalize(v) for v in product(range(workers),repeat=5) if len(set(v))==workers})


def day_jobs(day):
    result = {}
    for i,s in enumerate(SYMBOLS,1):
        stock = generate(i,day)
        updates = [int(r["time"]) for r in stock if r["action_type"]!=b"F"]
        # Two initial sides and the baseline precede all price changes.
        # The final deletion occurs after the window and gives no deadline.
        result[s] = [(t,updates[j+1] if 3<=j<len(updates)-2 else None) for j,t in enumerate(updates)]
    return result


def finishes(events,cost):
    # Independently solve max-plus completion by maintaining max(a_j - j * c).
    latest = None
    for k,(t,_,symbol,index,_) in enumerate(events):
        origin = t-k*cost
        latest = origin if latest is None else max(origin,latest)
        yield (symbol,index),latest+(k+1)*cost


def ranked(weeks,workers):
    totals = []
    for groups in partitions(workers):
        missed,extra,loads = 0,0,Counter()
        for day in weeks:
            for group in groups:
                loads[group] += sum(len(day[s]) for s in group)
                for reverse in (False,True):
                    events = sorted((t,priority,s,i,n) for priority,s in enumerate(sorted(group,reverse=reverse))
                                    for i,(t,n) in enumerate(day[s]))
                    for cost in COSTS:
                        shared = dict(finishes(events,cost))
                        for s in group:
                            dedicated = [e for e in events if e[2]==s]
                            for (_,i),own in finishes(dedicated,cost):
                                deadline = day[s][i][1]
                                if deadline is None:
                                    continue
                                finish = shared[s,i]
                                require(finish>=own,"impossible dedicated finish")
                                missed += own<deadline<=finish
                                if cost==300:
                                    extra += finish-own
        totals.append((missed,extra,max(loads.values()),groups))
    return sorted(totals)


def confirm(scores,workers,baseline,fit):
    misses,extra,peak,groups = scores[0]
    owners = {s:i for i,group in enumerate(groups) for s in group}
    require((fit["recoverable"],fit["added_ns"],fit["peak_jobs"])==(misses,extra,peak)
            and fit["partitions"]==len(scores) and fit["maps"]=={"interference":owners}
            and fit["owner_sha256"]=={"interference":digest(owners)},"wrong fit or tie break")
    cpu = {s:i%workers for i,s in enumerate(SYMBOLS)}
    hashed = {s:int(hashlib.sha256(("1729:XWAR:"+s).encode()).hexdigest()[:16],16)%workers for s in SYMBOLS}
    require(baseline["maps"]==dict(cpu=cpu,hash=hashed) and
            baseline["owner_sha256"]==dict(cpu=digest(cpu),hash=digest(hashed)),"incorrect baseline")


def check_transitions():
    """Enumerate actual quote outcomes and challenge every small table of margins."""
    from warsaw_validation import transitions
    names = ("a","b","c")
    pairs = ((0,1),(0,2),(1,2))
    labels = [(names[i],names[j]) for i,j in pairs]
    valid = rejected = 0
    for n in range(6):
        possible = set()
        for observations in combinations_with_replacement(list(product((0,1),repeat=3)),n):
            counts = tuple(sum(row[i] for row in observations) for i in range(3))
            overlaps = tuple(sum(row[i]*row[j] for row in observations) for i,j in pairs)
            possible.add((counts,overlaps))
        for counts in product(range(n+1), repeat=3):
            # Every pair is feasible by itself. Joint feasibility still needs testing.
            ranges = [range(max(0,counts[i]+counts[j]-n),min(counts[i],counts[j])+1) for i,j in pairs]
            for overlaps in product(*ranges):
                row = dict(eligible=n+1,intrinsic=1)
                for i,name in enumerate(names):
                    row[name+"_recoverable"] = counts[i]
                for (i,j),both in zip(pairs,overlaps):
                    key = names[i]+"_vs_"+names[j]
                    row[key+"_rescues"] = counts[j]-both
                    row[key+"_harms"] = counts[i]-both
                try:
                    transitions(row,names,labels,2)
                except ValueError:
                    require((counts,overlaps) not in possible,"feasible margins rejected")
                    rejected += 1
                else:
                    require((counts,overlaps) in possible,"infeasible margins accepted")
                    valid += 1
    require(valid and rejected,"missing transition test cases")
    return dict(feasible=valid,infeasible=rejected)


def check(root):
    weeks = [day_jobs(d) for d in TRAIN]
    counts = {s:sum(len(d[s]) for d in weeks) for s in SYMBOLS}
    require(set(counts.values())=={60},"fixture no longer has equal training load")
    scores = {w:ranked(weeks,w) for w in (1,2,4)}
    require([len(s) for s in scores.values()]==[1,15,10],"missing partition")
    sources,maps = set(),set()
    for name in ("study","training-copy","evaluation-copy","zero-exposure"):
        base = root/name
        plan = study.load(base/"precommit.json")
        require(plan["input_kind"]=="synthetic" and plan["training_dates"]==list(map(str,TRAIN))
                and tuple(plan["costs_ns"])==COSTS,"expected generated training setup")
        sources.add(digest(plan["sources"]))
        assignments = {}
        baseline = study.pinned(base/"baseline.json",base/"baseline.pin")
        candidate = study.pinned(base/"interference.json",base/"interference.pin")
        require(baseline["lock_sha256"]==plan["baseline_lock_sha256"]==candidate["baseline_lock_sha256"]
                and candidate["lock_sha256"]==plan["interference_lock_sha256"],"wrong training pins")
        require(baseline["features"]=={s:dict(count=n,work_ns=300*n) for s,n in counts.items()},
                "training feature drift")
        for w,table in scores.items():
            ref,fit = baseline["fits"][str(w)],candidate["fits"][str(w)]
            confirm(table,w,ref,fit)
            assignments[w] = {**ref["maps"],**fit["maps"]}
            bad = deepcopy(fit)
            bad["added_ns"] += 1
            try:
                confirm(table,w,ref,bad)
            except ValueError:
                pass
            else:
                raise AssertionError("accepted incorrect objective")
        require(digest(assignments)==plan["maps_sha256"],"assignment binding mismatch")
        maps.add(plan["maps_sha256"])
    require(len(maps)==1 and len(sources)==4,"assignment changed or fixture substitution absent")
    return dict(scope="generated_only",scores=scores,transition_cases=check_transitions(),distinct_sources=len(sources),maps_sha256=maps.pop())


if __name__=="__main__":
    os.umask(0o077)
    root,dest = map(Path,sys.argv[1:])
    result = check(root)
    write_lock(dest,result,private=True)
    print("All 26 partitions checked. Four different evaluation inputs gave identical training assignments.")
