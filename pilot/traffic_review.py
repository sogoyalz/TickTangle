"""Independent scalar pilot clocks and reconciliation of the saved version ledger."""
from collections import Counter, defaultdict
import csv
import gzip
from itertools import product
import zlib

import study
import traffic as t
from lock_maps import digest
from receipt import require


def scalar(db, meta, maps, chunk_size, *, census=None):
    """Replay in wire order without NumPy or the reverse look-ahead used in production."""
    names = meta["symbols"]
    targets = {loc for loc,name in names.items() if name in t.TARGETS}
    db.execute("create table screen(id integer primary key, next_t)")
    if targets:
        placeholders = ",".join("?" for _ in targets)
        # GROUPS skips all peers at the current timestamp. Filter to windows only
        # after computing the next distinct timestamp across the complete session.
        rows = db.execute(f"""select id,t,min(t) over (
            partition by loc order by t groups between 1 following and 1 following)
            from job where loc in ({placeholders})""",tuple(targets))
        db.executemany("insert into screen values(?,?)",((i,n) for i,ts,n in rows if t.window(ts)))
    owners = {w:t.resolve(maps,names,w) for w in t.WORKER_COUNTS}
    shared, dedicated, entered = Counter(), Counter(), Counter()
    edges = iter(t.EDGES)
    edge = next(edges) if census is not None else None

    def snapshot(at):
        # All jobs admitted before the cut are ready. Their remaining work is
        # exactly the time from the cut to the last scheduled finish.
        for lane,end in shared.items():
            cost = lane[2]
            jobs = entered[lane]
            residual = max(0,end-at)
            census[lane,at,"entered"] = jobs
            census[lane,at,"done"] = jobs-(residual+cost-1)//cost
            census[lane,at,"service"] = jobs*cost-residual

    for key,loc,ts,later,deadline in db.execute("""
        select j.id,j.loc,j.t,s.next_t,case when v.id is null then -1
            when v.deadline is null then 0 else v.deadline end
        from job j left join screen s on j.id=s.id left join version v on s.id=v.id
        order by j.id"""):
        selected = loc in targets and t.window(ts) is not None
        own, arms = {}, {}
        while edge is not None and edge<=ts:
            snapshot(edge)
            edge = next(edges,None)
        for cost in t.COSTS:
            if loc in targets:
                dedicated[loc,cost] = max(ts,dedicated[loc,cost])+cost
                own[cost] = dedicated[loc,cost]
            for w in t.WORKER_COUNTS:
                ends = []
                for method in t.METHODS:
                    lane = w,method,cost,owners[w][method][loc]
                    start = max(shared[lane],ts)
                    shared[lane] = start+cost
                    entered[lane] += 1
                    if selected:
                        ends.append(shared[lane])
                if selected:
                    arms[w,cost] = tuple(ends)
        if selected:
            # Match the output ordering independently of the order of clock updates.
            yield key,loc,ts,later or 0,deadline,own,{k:arms[k] for k in product(t.WORKER_COUNTS,t.COSTS)}
    while edge is not None:
        snapshot(edge)
        edge = next(edges,None)


def intervals(rows):
    """One row per non-reference map and window. Positive net favors the alternative."""
    indexed = {(r["window"],r["workers"],r["cost"],r["method"]):r for r in rows}
    out = []
    for label,w,c,m in product(t.WINDOWS,t.WORKER_COUNTS,t.COSTS,("count","peak")):
        ref,other = (indexed[label,w,c,key] for key in ("hash",m))
        n = ref["eligible"]
        net = ref["recoverable"]-other["recoverable"]
        require(n==other["eligible"] and ref["intrinsic"]==other["intrinsic"] and
                net==other["rescues"]-other["harms"],"unmatched interval")
        out.append(dict(window=label,workers=w,cost_ns=c,method=m,eligible=n,
                        hash_recoverable=ref["recoverable"],alternative_recoverable=other["recoverable"],
                        rescues=other["rescues"],harms=other["harms"],net=net,
                        net_per_10000=10000*net/n if n else None,
                        added_delay_difference_ns=other["added_ns"]-ref["added_ns"],
                        lost_lifetime_difference_ns=other["lost_ns"]-ref["lost_ns"]))
    return out


COUNTS = ("eligible","censored","expired","intrinsic","recoverable","rescues","harms",
          "added_ns","lost_ns","lifetime_ns")
JOB_FIELDS = ("jobs","no_later_job","candidates")
VERSION_HEADER = ["id","symbol","window","arrival_ns","deadline_ns","workers","cost_ns",
                  "isolated_finish_ns","hash_finish_ns","count_finish_ns","peak_finish_ns"]


def ledger(folder, locates):
    counts = defaultdict(Counter)
    minutes = defaultdict(set)
    witnesses = defaultdict(list)
    seconds = Counter()
    previous, last_ts = 0,-1
    with gzip.open(folder/"versions.csv.gz","rt",encoding="ascii",newline="") as src:
        reader = csv.reader(src,strict=True)
        require(next(reader,None)==VERSION_HEADER,"incorrect version header")
        for first in reader:
            key,symbol,label,arrival,deadline = first[:5]
            key,arrival,deadline = int(key),int(arrival),int(deadline or 0)
            require(key>previous and arrival>=last_ts and t.window(arrival)==label and
                    symbol in locates and symbol in t.TARGETS and
                    (not deadline or arrival<deadline<86400*10**9),"invalid pilot version")
            previous,last_ts = key,arrival
            if deadline:
                seconds[str(arrival//10**9)] += 1
            own_by_cost = {}
            for i,(w,c) in enumerate(product(t.WORKER_COUNTS,t.COSTS)):
                row = first if i==0 else next(reader,None)
                require(row and len(row)==len(VERSION_HEADER) and row[:5]==[str(key),symbol,label,str(arrival),str(deadline or "")] and
                        row[5:7]==[str(w),str(c)],"missing or unpaired version")
                own,*ends = map(int,row[7:])
                require(own>=arrival+c and own_by_cost.setdefault(c,own)==own and
                        min(ends)>=own and (w!=1 or len(set(ends))==1),"invalid pilot clocks")
                for method,end in zip(t.METHODS,ends):
                    a = counts[label,w,c,method,symbol]
                    if not deadline:
                        a["censored"]+=1
                        continue
                    a.update(eligible=1, expired=int(end>=deadline), intrinsic=int(own>=deadline),
                             recoverable=int(own<deadline<=end), rescues=int(end<deadline<=ends[0]),
                             harms=int(ends[0]<deadline<=end), added_ns=end-own,
                             lost_ns=min(end,deadline)-min(own,deadline),lifetime_ns=deadline-arrival)
                    if own<deadline<=end:
                        minutes[w,c,method].add(arrival//t.MINUTE)
                        if w==2 and method=="hash" and len(witnesses[c])<10:
                            witnesses[c].append(dict(id=key,loc=locates[symbol],cost=c,deadline=deadline,
                                                     own=own,shared=end))
    expected = [r for c in t.COSTS for r in witnesses[c]]
    saved = study.load(folder/"witnesses.json")
    require(len(saved)==len(expected),"missing pilot witnesses")
    for row in saved:
        start = row.pop("first")
        require(type(start) is int and 0<start<=row["id"],"invalid busy period boundary")
    require(digest(expected)==digest(saved),"witnesses differ from versions")
    return counts,minutes,dict(seconds)


def read_rows(stream, columns):
    rows = csv.DictReader(stream,strict=True)
    require(rows.fieldnames==columns,"wrong pilot table schema")
    for row in rows:
        require(None not in row and None not in row.values(),"wrong pilot row width")
        yield row


REMOVAL_HEADER = ["id","cost_ns","worker","symbol","busy_start_id","rivals_present","rivals_checked",
                  "rival","rival_jobs","shared_finish_ns","isolated_finish_ns","deadline_ns",
                  "without_rival_ns","saved_ns","rescued"]


def check_removals(folder,names,owners):
    with (folder/"removals.csv").open(newline="") as src:
        rows = read_rows(src,REMOVAL_HEADER)
        for item in study.load(folder/"witnesses.json"):
            symbol = names[item["loc"]]
            worker = owners[symbol]
            seen = set()
            previous = None
            size = None
            while True:
                row = next(rows,None)
                require(row is not None,"missing marginal intervention")
                rival = row["rival"]
                n = int(row["rivals_present"])
                jobs = int(row["rival_jobs"])
                order = -jobs,rival
                require(n>0 and (size is None or size==n) and 0<jobs<=item["id"]-item["first"] and
                        rival!=symbol and rival not in seen and owners[rival]==worker and
                        (previous is None or previous<order),"invalid rival list")
                seen.add(rival)
                previous,size = order,n
                end = int(row["without_rival_ns"])
                require(item["own"]<=end<=item["shared"] and (n!=1 or end==item["own"]) and
                        item["shared"]-end<=jobs*item["cost"],"invalid rival finish")
                expected = [item["id"],item["cost"],worker,symbol,item["first"],n,min(10,n),rival,jobs,
                            item["shared"],item["own"],item["deadline"],end,item["shared"]-end,
                            int(end<item["deadline"])]
                require(list(row.values())==list(map(str,expected)),"inconsistent rival receipt")
                if len(seen)==min(10,n):
                    break
        require(next(rows,None) is None,"extra rival intervention")


def checked_counts(row, expected):
    values = {k:int(row[k]) for k in COUNTS+JOB_FIELDS}
    require(all(values[k]==expected[k] for k in COUNTS) and min(values.values())>=0 and
            values["eligible"]+values["censored"]<=values["jobs"] and
            values["no_later_job"]+values["candidates"]<=values["jobs"],"incorrect pilot counts")
    for k,v in t.metrics(values).items():
        require(row[k]==("" if v is None else str(v)),"pilot count or rate mismatch")
    return values


def check_csv(path, rows):
    with path.open(newline="") as src:
        reader = csv.DictReader(src,strict=True)
        for row in rows:
            require(reader.fieldnames==list(row) and next(reader,None)=={
                k:"" if v is None else str(v) for k,v in row.items()},"incorrect "+path.name)
        require(next(reader,None) is None,"unexpected "+path.name+" rows")


def utilization(folder):
    result = {}
    single = {}
    with (folder/"utilization.csv").open(newline="") as stream:
        reader = read_rows(stream,["window","workers","method","cost","worker","arrivals","completions",
                                   "pending_start","pending_end","remaining_start_ns","remaining_end_ns",
                                   "busy_ns","utilization","offered_load"])
        for label,w,m,c in product(t.WINDOWS,t.WORKER_COUNTS,t.METHODS,t.COSTS):
            jobs = peak = busy = 0
            for worker in range(w):
                row = next(reader,None)
                require(row and [row[k] for k in ("window","workers","method","cost","worker")]==
                        [label,str(w),m,str(c),str(worker)],"missing worker service")
                a,d,left,right,begin,end,ns = (int(row[k]) for k in ("arrivals","completions",
                    "pending_start","pending_end","remaining_start_ns","remaining_end_ns","busy_ns"))
                require(min(a,d,left,right,begin,end,ns)>=0 and ns<=t.SPAN and a+left==d+right
                        and begin+a*c==ns+end and 0<=left*c-begin<c and 0<=right*c-end<c
                        and row["utilization"]==str(ns/t.SPAN) and row["offered_load"]==str(a*c/t.SPAN),
                        "invalid worker balance")
                if w==1:
                    require(single.setdefault((label,c),(a,d,left,right,begin,end,ns))==
                            (a,d,left,right,begin,end,ns),"inconsistent single-worker service")
                jobs += a
                peak = max(peak,a)
                busy = max(busy,ns)
            result[label,w,m,c] = jobs,peak*c/t.SPAN,busy/t.SPAN
        require(next(reader,None) is None,"extra worker service rows")
    return result


def reconcile(folder,record):
    names = {int(k):v for k,v in study.load(folder/"directory.json").items()}
    locates = {name:k for k,name in names.items()}
    require(len(locates)==len(names)>0,"invalid symbol directory")
    session = study.load(folder/"session.json")
    present = sorted(set(t.TARGETS).intersection(locates))
    require(session["absent"]==record["absent"]==sorted(set(t.TARGETS)-set(present)) and
            study._sha256(session["semantic_sha256"]),"incorrect target directory")
    maps = study.load(folder/"assignments.json")
    require(set(maps)==set(map(str,t.WORKER_COUNTS)),"invalid pilot worker grid")
    for w in t.WORKER_COUNTS:
        owners = maps[str(w)]
        require(set(owners)==set(t.METHODS) and all(set(row)==set(locates) and
                all(type(v) is int and 0<=v<w for v in row.values()) for row in owners.values()) and
                all(owners["hash"][s]==t.stable_owner(s,t.SEED,w) for s in locates),"invalid pilot assignments")
    if record["stage"]=="freeze":
        lock = study.load(folder/"lock.json")
        demand = study.load(folder/"demand.json")
        require(digest(lock)==digest(dict(features=demand,maps=maps,semantic_sha256=session["semantic_sha256"]))
                and digest(t.placements(demand))==digest(maps),"pilot training lock mismatch")
    counts,minutes,seconds = ledger(folder,locates)
    check_removals(folder,names,maps["2"]["hash"])
    require(digest(seconds)==digest(session["eligible_by_second"]),"incorrect exposure by second")
    check_csv(folder/"exposure.csv",(dict(window=label,second=i,eligible=seconds.get(str(start//10**9+i),0))
              for label,start in t.WINDOWS.items() for i in range(300)))
    services = utilization(folder)
    totals = defaultdict(Counter)
    summary = []
    with (folder/"targets.csv").open(newline="") as a,(folder/"summary.csv").open(newline="") as b:
        keys = ["window","workers","method","cost"]
        counts_header = ["jobs","no_later_job","candidates",*COUNTS,"recoverable_per_10000","intrinsic_per_10000"]
        targets = read_rows(a,keys+["symbol","category"]+(counts_header if present else ["eligible"]))
        windows = read_rows(b,["date","clock",*keys,"all_jobs","max_offered_load","max_utilization","episodes",
                               "median_added_ns","p50_added_ns","p95_added_ns","p99_added_ns","p99.9_added_ns",
                               "p99.99_added_ns",*counts_header])
        for label,w,m,c in product(t.WINDOWS,t.WORKER_COUNTS,t.METHODS,t.COSTS):
            key = dict(window=label,workers=w,method=m,cost=c)
            labels = {k:str(v) for k,v in key.items()}
            total = Counter()
            for s in present:
                row = next(targets,None)
                require(row and all(row[k]==v for k,v in labels.items()) and row["symbol"]==s and
                        row["category"]==("ETF" if s in t.ETFS else "stock"),"missing target")
                total.update(checked_counts(row,counts[label,w,c,m,s]))
            row = next(windows,None)
            require(row and row["date"]==record["day"] and row["clock"]=="exchange_ns" and
                    all(row[k]==v for k,v in labels.items()),"missing window")
            require(tuple(row[k] for k in ("all_jobs","max_offered_load","max_utilization"))==
                    tuple(map(str,services[label,w,m,c])),"inconsistent service summary")
            values = checked_counts(row,total)
            require(all(values[k]==total[k] for k in JOB_FIELDS),"target jobs disagree")
            totals[w,c,m].update(values)
            summary.append(dict(key,**values))
        require(next(targets,None) is None and next(windows,None) is None,"unexpected pilot rows")
    check_csv(folder/"paired.csv",intervals(summary))
    expected = {f"{w}/{c}/{m}":dict(t.metrics(values),minutes=len(minutes[w,c,m]))
                for (w,c,m),values in totals.items()}
    check_totals(expected)
    require(digest(study.load(folder/"totals.json"))==digest(expected),"totals disagree with ledger")
    if record["stage"]=="compare":
        screen = t.assess([record["training_totals"],expected])
        require(digest(screen)==digest(study.load(folder/"screen.json")),"invalid pilot screen")


def check(folder,record):
    try:
        reconcile(folder,record)
    except (gzip.BadGzipFile,EOFError,zlib.error,csv.Error,KeyError,TypeError,AttributeError,IndexError) as exc:
        raise ValueError("malformed pilot evidence") from exc


def check_totals(rows):
    """Validate the first-day counts carried by a standalone comparison."""
    require(set(rows)=={f"{w}/{c}/{m}" for w,c,m in product(t.WORKER_COUNTS,t.COSTS,t.METHODS)},
            "incorrect training grid")
    fixed = rows["1/50/hash"]
    for w,c,m in product(t.WORKER_COUNTS,t.COSTS,t.METHODS):
        row = rows[f"{w}/{c}/{m}"]
        ref = rows[f"{w}/{c}/hash"]
        counts = {k:row[k] for k in COUNTS+JOB_FIELDS}
        require(all(type(x) is int and x>=0 for x in counts.values()) and
                all(row[k]==fixed[k] for k in ("eligible","censored","jobs","no_later_job","lifetime_ns")) and
                row["intrinsic"]==rows[f"1/{c}/hash"]["intrinsic"] and
                row["candidates"]+row["no_later_job"]<=row["jobs"] and
                row["eligible"]+row["censored"]<=row["jobs"] and
                row["lost_ns"]<=min(row["lifetime_ns"],row["added_ns"]) and
                row["recoverable"]-row["harms"]==ref["recoverable"]-row["rescues"]>=0 and
                row["rescues"]<=row["eligible"]-row["expired"] and
                (m!="hash" or row["rescues"]==row["harms"]==0) and
                (w!=1 or digest(row)==digest(ref)) and
                type(row["minutes"]) is int and 0<=row["minutes"]<=min(15,row["recoverable"]) and
                bool(row["minutes"])==bool(row["recoverable"]) and
                digest(row)==digest(dict(t.metrics(counts),minutes=row["minutes"])),
                "invalid training counts")
