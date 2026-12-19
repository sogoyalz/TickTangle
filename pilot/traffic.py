"""Development pilot mechanics. All times and bucket work are integer nanoseconds."""
import hashlib
from collections import Counter, defaultdict

import numpy as np

from baselines import pack, stable_owner
from market_baseline_lock import BUCKET_NS, COST_NS, OPEN_NS, SEED, TARGETS, WORKER_COUNTS
from paired import _ranked
from receipt import require

MINUTE = 60_000_000_000
SPAN = 5 * MINUTE
WINDOWS = {"10:00": 600 * MINUTE, "12:00": 720 * MINUTE, "15:30": 930 * MINUTE}
WIDTHS = (BUCKET_NS, 1_000_000)
COSTS = (50, 100, 300, 600, 1000)
METHODS = ("hash", "count", "peak")
SHIFTS = tuple(range(SEED+1, SEED+20))
ETFS = {"QQQ", "SPY"}


def window(t):
    return next((k for k,start in WINDOWS.items() if start <= t < start+SPAN), None)


def threshold(histogram):
    """Lowest count among the largest ceil(N/100) occupied buckets, retaining ties."""
    left = (sum(histogram.values()) + 99)//100
    for n in sorted(histogram, reverse=True):
        left -= histogram[n]
        if left <= 0:
            return n
    return None


def bucket_features(db, symbols, width):
    """Keep only one open bucket and occupancy histograms in memory across the session."""
    hist = defaultdict(Counter)
    counts = Counter()
    previous = None
    ties = 0
    def close(index):
        if index is None:
            return
        label = window(OPEN_NS + width*index)
        for loc,n in counts.items():
            hist[loc][n] += 1
        if label is not None:
            db.executemany("insert into bursts values(?,?,?,?,?)",
                           ((width,label,index,loc,n) for loc,n in counts.items()))
        counts.clear()
    index = None
    for loc,t in db.execute("select loc,t from job order by id"):
        ties += previous == t
        previous = t
        bucket = (t-OPEN_NS)//width
        if bucket != index:
            close(index)
            index = bucket
        counts[loc] += 1
    close(index)
    stats = {}
    for loc,name in symbols.items():
        h = hist[loc]
        occupied = sum(h.values())
        median_rank = (occupied+1)//2
        median = None
        for n in sorted(h):
            median_rank -= h[n]
            if median_rank <= 0:
                median = n
                break
        stats[name] = dict(jobs=sum(n*c for n,c in h.items()), peak=max(h,default=0),
                           occupied=occupied, median=median, threshold=threshold(h))
    return stats, ties


def features(db, meta):
    db.execute("create table bursts(width, label, bucket, loc, jobs)")
    result = {}
    for width in WIDTHS:
        stats, ties = bucket_features(db, meta["symbols"], width)
        require({k:v["jobs"] for k,v in stats.items()} == dict(meta["job_counts"]), "lost bucket work")
        result[str(width)] = stats
    db.execute("create index by_window on bursts(width,label)")
    return result, ties


def placements(training):
    features = {name:dict(count=row["jobs"],work_ns=row["jobs"]*COST_NS,peak_ns=row["peak"]*COST_NS)
                for name,row in training[str(BUCKET_NS)].items()}
    maps = {}
    for w in WORKER_COUNTS:
        count = pack(features,w,"count")
        require(count == pack(features,w,"work_ns"), "count and constant-cost maps disagree")
        maps[str(w)] = dict(hash={s:stable_owner(s,SEED,w) for s in features},count=count,
                            peak=pack(features,w,"peak_ns"))
    return maps


def resolve(maps, symbols, workers):
    learned = maps[str(workers)]
    fallback = {name:stable_owner(name,SEED,workers) for name in symbols.values()}
    return {method:{loc:learned[method].get(name,fallback[name]) for loc,name in symbols.items()}
            for method in METHODS}


def rotation(seed, name, length):
    raw = hashlib.sha256(f"{seed}:{name}".encode()).digest()
    return int.from_bytes(raw[:8],"big") % length


def overlap(db, symbols, thresholds):
    """Shift each instrument inside the same five-minute window. Never shift scored arrivals."""
    rows = []
    for width in WIDTHS:
        length = SPAN//width
        for label,start in WINDOWS.items():
            first = (start-OPEN_NS)//width
            high = defaultdict(list)
            occupied = Counter()
            for bucket,loc,n in db.execute("select bucket,loc,jobs from bursts where width=? and label=?",
                                           (width,label)):
                name = symbols[loc]
                occupied[name] += 1
                cut = thresholds[str(width)].get(name,{}).get("threshold")
                if cut is not None and n >= cut:
                    high[name].append(bucket-first)
            observed = {}
            for seed in (None,*SHIFTS):
                # Rotation is a bijection, so the individual peak and number of
                # high buckets cannot change. Count only coincidences at target slots.
                slots = {}
                for name in TARGETS:
                    if name in high:
                        shift = 0 if seed is None else rotation(seed,name,length)
                        slots[name] = {(k+shift)%length for k in high[name]}
                union = set().union(*slots.values())
                others = Counter()
                if union:
                    for name,keys in high.items():
                        shift = 0 if seed is None else rotation(seed,name,length)
                        for k in keys:
                            j = (k+shift)%length
                            if j in union:
                                others[j] += 1
                for name in TARGETS:
                    keys = slots.get(name,())
                    count = sum(others[k] >= 2 for k in keys)
                    observed.setdefault(name,[]).append(count/len(keys) if keys else None)
            for name,values in observed.items():
                rows.append(dict(window=label,width_ns=width,symbol=name,present=name in symbols.values(),
                                 trained_threshold=thresholds[str(width)].get(name,{}).get("threshold"),
                                 empty_buckets=length-occupied[name],buckets=length,high=len(high.get(name,())),
                                 overlap=values[0],shifted=values[1:]))
    return rows


def finishes(times, cost, previous):
    """Exact FIFO for a subsequence in source order, including carried backlog."""
    if not len(times):
        return times
    offsets = np.arange(len(times),dtype=np.int64)*cost
    release = times-offsets
    release[0] = max(previous,int(release[0]))
    return np.maximum.accumulate(release)+offsets+cost


def next_jobs(db, targets):
    """First strictly later same-symbol job, including jobs after a window closes."""
    db.execute("create table screen(id integer primary key, next_t)")
    if not targets:
        return
    placeholders = ",".join("?" for _ in targets)
    def rows():
        latest = {}
        later = {}
        for key,loc,t in db.execute(
                f"select id,loc,t from job where loc in ({placeholders}) order by id desc",tuple(targets)):
            if latest.get(loc) != t:
                later[loc] = latest.get(loc)
                latest[loc] = t
            if window(t):
                yield key,later[loc]
    db.executemany("insert into screen values(?,?)",rows())


EDGES = tuple(edge for start in WINDOWS.values() for edge in (start,start+SPAN))


def service_prefix(census, lane, arrivals, ends, cost):
    """Count arrivals before the cut and completions through it, including partial service."""
    for edge in EDGES:
        if arrivals[0]>=edge:
            continue
        entered = int(arrivals.searchsorted(edge,side="left"))
        done = int(ends.searchsorted(edge,side="right"))
        partial = max(0,edge+cost-int(ends[done])) if done<len(ends) else 0
        census[lane,edge,"entered"] += entered
        census[lane,edge,"done"] += done
        census[lane,edge,"service"] += done*cost+partial


def service_rows(census, label, w, method, cost):
    start = WINDOWS[label]
    stop = start+SPAN
    for worker in range(w):
        lane = w,method if w>1 else "hash",cost,worker
        def value(edge,key):
            return census[lane,edge,key]
        def change(key):
            return value(stop,key)-value(start,key)
        def pending(edge):
            return value(edge,"entered")-value(edge,"done")
        def remaining(edge):
            return value(edge,"entered")*cost-value(edge,"service")
        busy = change("service")
        require(0<=busy<=SPAN and remaining(start)+cost*change("entered")==busy+remaining(stop),
                "invalid worker service balance")
        yield dict(window=label,workers=w,method=method,cost=cost,worker=worker,
                   arrivals=change("entered"),completions=change("done"),
                   pending_start=pending(start),pending_end=pending(stop),
                   remaining_start_ns=remaining(start),remaining_end_ns=remaining(stop),
                   busy_ns=busy,utilization=busy/SPAN,offered_load=change("entered")*cost/SPAN)


def queues(db, meta, maps, chunk_size=65536, *, census=None):
    """Yield target observations, holding only one ordered chunk of jobs in RAM."""
    names = meta["symbols"]
    targets = {loc for loc,name in names.items() if name in TARGETS}
    next_jobs(db,targets)
    require(meta["jobs"]*max(COSTS)+86_400_000_000_000 < 2**63, "FIFO time exceeds int64")
    tables = {}
    for w in WORKER_COUNTS:
        for method,owners in resolve(maps,names,w).items():
            if w==1 and method!="hash":
                continue
            table = np.zeros(max(names)+1,dtype=np.int32)
            for loc,worker in owners.items():
                table[loc] = worker
            tables[w,method] = table
    clocks = Counter()
    query = db.execute("""
        select j.id,j.loc,j.t,coalesce(s.next_t,0),case when v.id is null then -1
            when v.deadline is null then 0 else v.deadline end, s.id is not null
        from job j left join screen s on s.id=j.id left join version v on v.id=s.id
        order by j.id""")
    while True:
        chunk = query.fetchmany(chunk_size)
        if not chunk:
            break
        ids,locs,times,later,deadlines,selected = np.asarray(chunk,dtype=np.int64).T
        keep = np.flatnonzero(selected)
        solo = {}
        shared = {}
        for cost in COSTS:
            own = np.zeros(len(times),dtype=np.int64)
            for loc in targets:
                at = np.flatnonzero(locs==loc)
                if not len(at):
                    continue
                key = ("own",loc,cost)
                ends = finishes(times[at],cost,clocks[key])
                own[at] = ends
                clocks[key] = int(ends[-1])
            solo[cost] = own[keep]
        for (w,method),owners in tables.items():
            workers = owners[locs]
            for cost in COSTS:
                ends = np.empty(len(times),dtype=np.int64)
                for worker in range(w):
                    at = np.flatnonzero(workers==worker)
                    if not len(at):
                        continue
                    key = (w,method,cost,worker)
                    arrivals = times[at]
                    part = finishes(arrivals,cost,clocks[key])
                    if census is not None:
                        service_prefix(census,(w,method,cost,worker),arrivals,part,cost)
                    ends[at] = part
                    clocks[key] = int(part[-1])
                shared[w,method,cost] = ends[keep]
        for i,j in enumerate(keep):
            clocks_at_job = {(w,c):tuple(int(shared[w,m if w>1 else "hash",c][i]) for m in METHODS)
                             for w in WORKER_COUNTS for c in COSTS}
            yield (int(ids[j]),int(locs[j]),int(times[j]),int(later[j]),int(deadlines[j]),
                   {c:int(solo[c][i]) for c in COSTS},clocks_at_job)


def verify_witnesses(db, owners, witnesses):
    """Independently find the last idle boundary, then replay each short worker suffix."""
    if not witnesses:
        return
    stop = max(v["id"] for v in witnesses)
    ready, start = Counter(), {}
    by_id = defaultdict(list)
    for example in witnesses:
        by_id[example["id"]].append(example)
    for key,loc,t in db.execute("select id,loc,t from job where id<=? order by id",(stop,)):
        worker = owners[loc]
        for cost in COSTS:
            lane = worker,cost
            if t >= ready[lane]:
                start[lane] = key
            ready[lane] = max(t,ready[lane])+cost
        for item in by_id.get(key,()):
            lane = worker,item["cost"]
            item["first"] = start[lane]
            require(ready[lane] == item["shared"], "scalar worker disagreement")
    for item in witnesses:
        worker = owners[item["loc"]]
        shared = own = 0
        for loc,t in db.execute("select loc,t from job where id between ? and ? order by id",
                                (item["first"],item["id"])):
            if owners[loc] == worker:
                shared = max(t,shared)+item["cost"]
            if loc == item["loc"]:
                own = max(t,own)+item["cost"]
        require((shared,own)==(item["shared"],item["own"]) and own < item["deadline"] <= shared,
                "witness does not reproduce from idle")


def witness_removals(db, owners, names, witnesses):
    """Marginal removals for up to ten busiest rivals per witness, never shortening the prefix."""
    rows = []
    for item in witnesses:
        target, cost = item["loc"], item["cost"]
        bounds = item["first"],item["id"]
        worker = owners[target]
        counts = {loc:n for loc,n in db.execute(
            "select loc,count(*) from job where id between ? and ? group by loc",bounds)
            if owners[loc]==worker and loc!=target}
        selected = sorted(counts,key=lambda loc:(-counts[loc],names[loc]))[:10]
        require(selected,"recoverable witness lacks rivals")
        removed = dict.fromkeys(selected,0)
        full = own = 0
        for loc,arrival in db.execute("select loc,t from job where id between ? and ? order by id",bounds):
            if owners[loc]!=worker:
                continue
            full = max(full,arrival)+cost
            if loc==target:
                own = max(own,arrival)+cost
            for rival in selected:
                if loc!=rival:
                    removed[rival] = max(removed[rival],arrival)+cost
        require((own,full)==(item["own"],item["shared"]) and own<item["deadline"]<=full,
                "unreconciled isolation witness")
        for rival,end in removed.items():
            require(own<=end<=full,"invalid rival removal")
            rows.append(dict(id=item["id"],cost_ns=cost,worker=worker,symbol=names[target],
                             busy_start_id=bounds[0],rivals_present=len(counts),rivals_checked=len(selected),
                             rival=names[rival],rival_jobs=counts[rival],shared_finish_ns=full,
                             isolated_finish_ns=own,deadline_ns=item["deadline"],without_rival_ns=end,
                             saved_ns=full-end,rescued=int(end<item["deadline"])))
    return rows


def metrics(counts):
    n = counts["eligible"]
    require(counts["expired"] == counts["intrinsic"] + counts["recoverable"] <= n
            and counts["recoverable"] <= counts["candidates"] <= counts["jobs"],
            "inconsistent miss or candidate count")
    return {**counts,"recoverable_per_10000":10000*counts["recoverable"]/n if n else None,
            "intrinsic_per_10000":10000*counts["intrinsic"]/n if n else None}


def score(db, meta, maps, writer, chunk_size=65536, *, replay=queues):
    names = meta["symbols"]
    present = set(names.values()).intersection(TARGETS)
    zero = dict.fromkeys(("jobs","no_later_job","candidates","eligible","censored","expired",
                          "intrinsic","recoverable","rescues","harms","added_ns","lost_ns","lifetime_ns"),0)
    counts = {(label,w,c,m,s):Counter(zero) for label in WINDOWS for w in WORKER_COUNTS
              for c in COSTS for m in METHODS for s in present}
    minutes = defaultdict(set)
    witnesses = defaultdict(list)
    per_second = Counter()
    cells = {cell:i for i,cell in enumerate(
        (label,w,c,m) for label in WINDOWS for w in WORKER_COUNTS for c in COSTS for m in METHODS)}
    db.execute("create table delays(cell integer,delta integer)")
    writer.writerow(["id","symbol","window","arrival_ns","deadline_ns","workers","cost_ns",
                     "isolated_finish_ns","hash_finish_ns","count_finish_ns","peak_finish_ns"])
    census = Counter()
    for key,loc,t,later,deadline,own,arms in replay(db,meta,maps,chunk_size,census=census):
        label = window(t)
        symbol = names[loc]
        if deadline > 0:
            require(t < later <= deadline, "successor precedes next same-symbol job")
            per_second[label,t//10**9] += 1
        for (w,c),ends in arms.items():
            if deadline >= 0:
                writer.writerow([key,symbol,label,t,deadline or "",w,c,own[c],*ends])
            if w==1:
                require(len(set(ends))==1, "one-worker disagreement")
            for m,end in zip(METHODS,ends):
                r = counts[label,w,c,m,symbol]
                require(end >= own[c], "isolation dominance violated")
                r["jobs"] += 1
                r["no_later_job"] += later == 0
                candidate = later > 0 and end >= later and end > own[c]
                r["candidates"] += candidate
                if deadline <= 0:
                    r["censored"] += deadline == 0
                    continue
                intrinsic = own[c] >= deadline
                missed = end >= deadline
                recoverable = missed and not intrinsic
                require(not recoverable or candidate, "screen omitted a recoverable version")
                r.update(eligible=1,expired=int(missed),intrinsic=int(intrinsic),
                         recoverable=int(recoverable),rescues=int(end < deadline <= ends[0]),
                         harms=int(ends[0] < deadline <= end),added_ns=end-own[c],
                         lost_ns=min(end,deadline)-min(own[c],deadline),lifetime_ns=deadline-t)
                db.execute("insert into delays values(?,?)",(cells[label,w,c,m],end-own[c]))
                if recoverable:
                    minutes[w,c,m].add(t//MINUTE)
                    if w==2 and m=="hash" and len(witnesses[c])<10:
                        witnesses[c].append(dict(id=key,loc=loc,cost=c,deadline=deadline,own=own[c],shared=end))
    cases = [v for cost in COSTS for v in witnesses[cost]]
    verify_witnesses(db,resolve(maps,names,2)["hash"],cases)
    db.execute("create index delay_order on delays(cell,delta)")
    summary, instruments, utilization = [], [], []
    for label,start in WINDOWS.items():
        n_versions,episodes = db.execute("""
            select count(*),count(distinct v.episode) from screen s join version v on s.id=v.id
            where v.deadline is not null and v.t>=? and v.t<?""",(start,start+SPAN)).fetchone()
        jobs = dict(db.execute("select loc,sum(jobs) from bursts where width=? and label=? group by loc",
                               (BUCKET_NS,label)))
        for w in WORKER_COUNTS:
            for method,owners in resolve(maps,names,w).items():
                work = Counter()
                for loc,n in jobs.items():
                    work[owners[loc]] += n
                for cost in COSTS:
                    service = list(service_rows(census,label,w,method,cost))
                    require(all(row["arrivals"]==work[row["worker"]] for row in service),
                            "worker arrivals disagree with bucket counts")
                    utilization.extend(service)
                    total = Counter(zero)
                    for symbol in sorted(present):
                        r = counts[label,w,cost,method,symbol]
                        h = counts[label,w,cost,"hash",symbol]
                        require(h["recoverable"]-r["recoverable"] == r["rescues"]-r["harms"],
                                "unpaired transitions")
                        instruments.append(dict(window=label,workers=w,method=method,cost=cost,symbol=symbol,
                                                category="ETF" if symbol in ETFS else "stock",**metrics(r)))
                        total.update(r)
                    n = total["eligible"]
                    require(n==n_versions==sum(v for (k,_),v in per_second.items() if k==label),
                            "unmatched exposure")
                    # Only an internally assigned integer goes into this SQL fragment.
                    cell = cells[label,w,cost,method]
                    dist = _ranked(db,f"(select delta from delays where cell={cell})","delta",n,episodes)
                    tails = {k+"_added_ns":v for k,v in dist.items() if k.startswith("p")}
                    summary.append(dict(window=label,workers=w,method=method,cost=cost,
                                        all_jobs=sum(work.values()),max_offered_load=max(work.values(),default=0)*cost/SPAN,
                                        max_utilization=max(row["utilization"] for row in service),
                                        episodes=episodes,median_added_ns=dist["p50"],**tails,**metrics(total)))
    totals = {}
    for w in WORKER_COUNTS:
        for c in COSTS:
            for m in METHODS:
                pooled = Counter(zero)
                for r in summary:
                    if (r["workers"],r["cost"],r["method"])==(w,c,m):
                        pooled.update({key:r[key] for key in zero})
                totals[f"{w}/{c}/{m}"] = dict(**metrics(pooled),minutes=len(minutes[w,c,m]))
    return dict(totals=totals,summary=summary,utilization=utilization,instruments=instruments,witnesses=cases,
                eligible_by_second={str(t):v for (_,t),v in per_second.items()},
                absent=sorted(set(TARGETS)-present))


def lifetimes(db):
    """Exact empirical CDF, one observation per eligible version regardless of arm count."""
    for label,start in WINDOWS.items():
        for ns,n,leq,total in db.execute("""
                select deadline-t, count(*), sum(count(*)) over(order by deadline-t),
                       sum(count(*)) over()
                from screen s join version v on s.id=v.id
                where t>=? and t<? and deadline is not null
                group by deadline-t order by deadline-t""",(start,start+SPAN)):
            yield label,ns,n,leq,total


def assess(days):
    """Mechanical screen only. Never authorizes promotion, calibration or held-out access."""
    require(len(days)==2, "need both pilot sessions")
    evidence = {}
    for c in COSTS:
        rows = [d[f"2/{c}/hash"] for d in days]
        n = sum(r["eligible"] for r in rows)
        p = sum(r["recoverable"] for r in rows)
        enough = n>=100000 and all(r["eligible"]>0 for r in rows)
        meets = enough and p>=100 and 10000*p>=n and all(r["recoverable"]>=10 and r["minutes"]>=2 for r in rows)
        evidence[str(c)] = dict(eligible=n,recoverable=p,exposure_sufficient=enough,meets_floor=meets,
                                rate=10000*p/n if n else None,
                                candidates=sum(r["candidates"] for r in rows))
    adjacent = any(evidence[str(a)]["meets_floor"] and evidence[str(b)]["meets_floor"]
                   for a,b in ((50,100),(100,300)))
    return dict(costs=evidence,adjacent_floor=adjacent,
                status="insufficient_exposure" if not all(e["exposure_sufficient"] for e in evidence.values())
                else "calibration_review_only" if adjacent else "floor_not_met")


def headroom(symbols, features, maps):
    """Whole-session upper envelope at the fixed comparison cost, not simultaneous demand."""
    rows = []
    for w in WORKER_COUNTS:
        for method,owners in resolve(maps,symbols,w).items():
            for width in WIDTHS:
                stats = features[str(width)]
                total, peaks = Counter(), Counter()
                for loc,worker in owners.items():
                    row = stats[symbols[loc]]
                    total[worker] += row["jobs"]*COST_NS
                    peaks[worker] += row["peak"]*COST_NS
                demand = sum(total.values())
                for worker in range(w):
                    rows.append(dict(workers=w,method=method,worker=worker,width_ns=width,cost=COST_NS,
                                     assigned_work_ns=total[worker],peak_sum_ns=peaks[worker],
                                     headroom_ns=width-peaks[worker],
                                     max_to_mean=max(total.values())*w/demand if demand else None))
    return rows


def occupancy(db, names, training):
    """Use training rank for both days so the displayed rows cannot chase outcomes."""
    stats = training[str(BUCKET_NS)]
    ranked = sorted(stats,key=lambda s:(-stats[s]["occupied"],s))[:10]
    by_minute = Counter()
    for loc,bucket in db.execute("select loc,bucket from bursts where width=?",(BUCKET_NS,)):
        if names[loc] in ranked:
            by_minute[names[loc], (OPEN_NS+bucket*BUCKET_NS)//MINUTE] += 1
    present = set(names.values())
    return {s:[by_minute[s,start//MINUTE+i] for start in WINDOWS.values() for i in range(5)]
            if s in present else None for s in ranked}
