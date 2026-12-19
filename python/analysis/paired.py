"""Phase 7 descriptive statistics. One paired observation per session."""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import zip_longest
from statistics import mean

from receipt import require

OPEN = 34200*10**9
CLOSE = 57600*10**9
ARMS = ("hash", "cpu")


def rates(counts):
    n = counts["eligible"]
    net = counts["rescues"]-counts["harms"]
    require(net == counts["hash_p"]-counts["cpu_p"], "inconsistent transitions")
    out = {**counts, "net": net}
    for name in ("intrinsic", "hash_p", "cpu_p", "net", "hash_expired", "cpu_expired"):
        out[name+"_per_10000"] = 10000*out[name]/n if n else None
    for method in ARMS:
        require(counts[method+"_expired"] == counts["intrinsic"]+counts[method+"_p"], "E != I + P")
        out[method+"_extra_lost_fraction"] = counts[method+"_lost_ns"]/counts["lifetime_ns"] if n else None
    out["relative_reduction"] = net/counts["hash_p"] if counts["hash_p"] else None
    return out


def zero():
    return Counter(dict.fromkeys(("eligible", "censored", "rescues", "harms", "intrinsic", "lifetime_ns",
                                  *(m+s for m in ARMS for s in ("_p", "_expired", "_delay_ns", "_lost_ns", "_useful_ns"))), 0))


def _ranked(db, table, expr, n, groups):
    """Fetch all supported nearest ranks from one ordered pass, including ties."""
    result = dict(n=n, episodes=groups)
    wanted = {}
    for q in (5000, 9500, 9900, 9990, 9999):
        rank = (n*q+9999)//10000
        key = f"p{q/100:g}"
        result[key] = None
        if (q == 5000 and n) or (n-rank >= 100 and groups >= 2):
            wanted[key] = rank
    if wanted:
        ranks = sorted(set(wanted.values()))
        params = ",".join("?" for _ in ranks)
        values = dict(db.execute(f"""
            select position, value from (
                select row_number() over (order by {expr}) as position, {expr} as value
                from {table}
            ) where position in ({params})""", ranks))
        require(set(values) == set(ranks), "missing quantile rank")
        result.update({key: values[rank] for key,rank in wanted.items()})
    return result


def quantiles(db, table, expr, episodes):
    n, groups = db.execute(f"select count(*),count(distinct {episodes}) from {table}").fetchone()
    return _ranked(db, table, expr, n, groups)


def timings(db):
    # Strict FIFO validation starts a new busy period exactly when s == t.
    # An arriving job at the previous finish is the first job of a new period.
    results = {}
    for label, table, groups in (
        ("jobs", "job j", "coalesce(sum(j.s=j.t),0)"),
        ("barriers", "job j join version v using(id) where v.successor is not null", "count(distinct v.episode)"),
    ):
        n, count, low, high = db.execute(
            f"select count(*),{groups},min(j.f-j.s),max(j.f-j.s) from {table}").fetchone()
        wait = _ranked(db, table, "j.s-j.t", n, count)
        # Adding one fixed cost preserves every rank. Never apply this shortcut
        # to variable costs, where the latency ordering can change.
        if low == high:
            latency = {key: value + low if key.startswith("p") and value is not None else value
                       for key,value in wait.items()}
        else:
            latency = _ranked(db, table, "j.f-j.t", n, count)
        results[label] = dict(wait_ns=wait, latency_ns=latency)
    return results


def pair(arms, *, market):
    a, b = (arms[m][0] for m in ARMS)
    for key in ("archive_sha256", "population_sha256", "semantic_sha256", "symbols", "workers",
                "cost_ns", "eligible", "censored", "masks"):
        require(a[key] == b[key], f"unmatched {key}")
    require(a["schema"] == b["schema"] == 6, "mapped receipts required")
    query = """select v.id,v.loc,v.t,v.deadline,j.own,j.f from version v join job j using(id) order by v.id"""
    symbols = {s: zero() for s in a["symbols"].values()}
    blocks = defaultdict(zero)
    strata = defaultdict(zero)
    totals = zero()
    for left, right in zip_longest(*(arms[m][1].execute(query) for m in ARMS)):
        require(left and right and left[:-1] == right[:-1], "unpaired quote")
        _, loc, t, deadline, own, h = left
        c = right[-1]
        require(a["workers"] != 1 or h == c, "one-worker disagreement")
        if market:
            require(OPEN <= t < CLOSE, "out-of-window version")
        row = zero()
        if deadline is None:
            row["censored"] = 1
        else:
            row.update(eligible=1, intrinsic=int(own >= deadline), lifetime_ns=deadline-t,
                       rescues=int(own < deadline and c < deadline <= h),
                       harms=int(own < deadline and h < deadline <= c))
            for method, finish in zip(ARMS, (h, c)):
                row[method+"_expired"] = int(finish >= deadline)
                row[method+"_p"] = int(own < deadline <= finish)
                row[method+"_lost_ns"] = min(finish, deadline)-min(own, deadline)
                row[method+"_delay_ns"] = finish-own
                row[method+"_useful_ns"] = max(0, deadline-finish)
        totals.update(row)
        symbols[a["symbols"][loc]].update(row)
        period = "early" if t < OPEN+1800*10**9 else "middle" if t < CLOSE-1800*10**9 else "late"
        strata[period].update(row)
        for width in (1, 5, 15):
            blocks[f"{width}/{(t-OPEN)//(width*60*10**9)}"].update(row)
    require((totals["eligible"], totals["censored"]) == (a["eligible"], a["censored"]), "unmatched counts")
    return dict(status="valid" if totals["eligible"] else "zero_exposure", total=rates(totals),
                symbols={s: rates(v) for s,v in symbols.items()}, exclusions=a["masks"],
                blocks={k: rates(v) for k,v in blocks.items()}, strata={k: rates(v) for k,v in strata.items()},
                timings={m: timings(db) for m, (_, db) in arms.items()})


def pool(rows):
    total = zero()
    for r in rows:
        total.update({key: r[key] for key in total})
    return rates(total)


def summarize(days, expected, *, primary):
    require(len(expected) == len(set(expected)) == 3, "three distinct sessions required")
    if set(days) != set(expected) or any(r["status"] != "valid" for r in days.values()):
        return None
    totals = [d["total"] for d in days.values()]
    effects = [Fraction(10000*r["net"], r["eligible"]) for r in totals]
    symbols = {s: pool([d["symbols"][s] for d in days.values() if s in d["symbols"]])
               for s in sorted(set().union(*(d["symbols"] for d in days.values())))}
    fair = [10000*r["net"] >= -5*r["eligible"] for r in symbols.values() if r["eligible"] >= 10000]
    decision = None
    if primary and fair:
        decision = all(fair) and mean(effects) >= 1 and sum(e > 0 for e in effects) >= 2 and min(effects) >= -1
    ranges = {}
    for width in (1, 5, 15):
        omissions = []
        for day, effect in zip(days.values(), effects):
            row = day["total"]
            for k, block in day["blocks"].items():
                if k.startswith(f"{width}/") and 0 < block["eligible"] < row["eligible"]:
                    rest = Fraction(10000*(row["net"]-block["net"]), row["eligible"]-block["eligible"])
                    omissions.append(float((sum(effects)-effect+rest)/3))
        ranges[str(width)] = [min(omissions), max(omissions)] if omissions else None
    return dict(equal_day_per_10000=float(mean(effects)), daily_range=[float(min(effects)),float(max(effects))],
                exposure_weighted=pool(totals), symbols=symbols, fairness=all(fair) if fair else None,
                absent={d: sorted(set(symbols)-set(r["symbols"])) for d,r in days.items()},
                omit_one_block_range=ranges, practical_pass=decision)


def nested_workloads(arms, targets, top):
    """Replay the same target versions under nested fixed service populations."""
    targets = set(targets)
    levels = ("targets", "training_top_plus_targets", "full")
    result = {}
    for arm, (meta, db) in arms.items():
        clocks = {key: Counter() for key in levels}
        totals = {key: Counter(eligible=0, intrinsic=0, recoverable=0, jobs=0) for key in levels}
        cost = meta["cost_ns"]
        for loc, t, worker, finish, own, deadline in db.execute("""
            select j.loc,j.t,j.w,j.f,j.own,v.deadline from job j
            left join version v on j.id=v.id order by j.id"""):
            symbol = meta["symbols"][loc]
            previous = own
            for key in levels:
                if symbol not in targets and (key == "targets" or
                                              key == "training_top_plus_targets" and symbol not in top):
                    continue
                current = max(clocks[key][worker], t) + cost
                clocks[key][worker] = current
                counts = totals[key]
                counts["jobs"] += 1
                if key == "full":
                    require(current == finish, "full service recurrence mismatch")
                if symbol in targets and deadline is not None:
                    require(previous <= current, "nonmonotone nested finishes")
                    previous = current
                    counts.update(eligible=1, intrinsic=int(own >= deadline),
                                  recoverable=int(own < deadline <= current))
        result[arm] = totals
    require(len({(row["eligible"], row["intrinsic"]) for arm in result.values() for row in arm.values()}) == 1,
            "nested populations disagree")
    result["absent_targets"] = sorted(targets-set(arms["hash"][0]["symbols"].values()))
    return result
