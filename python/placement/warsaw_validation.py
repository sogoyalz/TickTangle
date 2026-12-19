"""Reconcile every cell of a three-map Warsaw comparison before pooling."""
from collections import Counter

from lock_maps import canonical


def require(condition, message):
    if not condition:
        raise ValueError(message)


def quantities(methods, pairs):
    return ("jobs", "window_jobs", "eligible", "censored", "intrinsic", "lifetime_ns", "isolated_useful_ns",
            *(m+"_"+field for m in methods for field in
              ("expired", "recoverable", "latency_ns", "added_delay_ns", "useful_ns", "extra_lost_ns")),
            *(a+"_vs_"+b+"_"+field for a,b in pairs for field in ("rescues","harms")))


def transitions(row, methods, pairs, workers):
    """The three pairwise tables must be marginals of one common binary population."""
    available = row["eligible"]-row["intrinsic"]
    misses = {m:row[m+"_recoverable"] for m in methods}
    common = Counter()
    for a,b in pairs:
        prefix = a+"_vs_"+b
        saved, harmed = row[prefix+"_rescues"],row[prefix+"_harms"]
        both = misses[b]-saved
        require(both==misses[a]-harmed and both>=0 and both+saved+harmed<=available,
                "impossible paired transition counts")
        require(workers!=1 or saved==harmed==0, "one-worker transition")
        common[a] += both
        common[b] += both
    # Triple intersection t must leave nonnegative counts in all eight cells.
    summed = sum(common.values())//2
    low = max(0,*(common[m]-misses[m] for m in methods))
    high = min(available-sum(misses.values())+summed,*(summed-common[m] for m in methods))
    require(low<=high,"no joint three-map population")


def reconcile_day(rows, symbols, methods, pairs, settings, summarize):
    require(set(rows)==set(settings), "missing or extra comparison setting")
    fields = quantities(methods,pairs)
    populations, isolated = {}, {}
    for key,(workers,cost) in settings.items():
        entry = rows[key]
        require(set(entry)=={"symbols","total"} and set(entry["symbols"])==set(symbols),
                "incomplete instrument set")
        totals = Counter()
        for symbol,r in entry["symbols"].items():
            require(all(type(r.get(k)) is int and r[k]>=0 for k in fields),"invalid count or duration")
            raw = {k:r[k] for k in fields}
            n = r["eligible"]
            require(0 < r["window_jobs"] <= r["jobs"] and n+r["censored"]<=r["window_jobs"]
                    and r["intrinsic"]<=n and r["isolated_useful_ns"]<=r["lifetime_ns"]
                    and (r["lifetime_ns"]>=n if n else not any(r[k] for k in fields if k not in
                        ("jobs","window_jobs","censored"))),"impossible exposure")
            population = tuple(r[k] for k in ("jobs","window_jobs","eligible","censored","lifetime_ns"))
            require(populations.setdefault(symbol,population)==population, "exposure differs across settings")
            for m in methods:
                expired,latency,added,useful,lost = (r[m+"_"+k] for k in
                    ("expired","latency_ns","added_delay_ns","useful_ns","extra_lost_ns"))
                require(expired<=n and latency>=added+n*cost and
                        useful+lost==r["isolated_useful_ns"] and lost<=added and
                        useful>=n-expired and (expired<n or useful==0) and
                        latency+useful>=r["lifetime_ns"],"invalid modeled time or expiration")
                own = (latency-added,r["intrinsic"],r["isolated_useful_ns"])
                require(isolated.setdefault((symbol,cost),own)==own,"different own-symbol clocks")
            transitions(r,methods,pairs,workers)
            require(canonical(summarize(raw))==canonical(r),"incorrect instrument metrics")
            totals.update(raw)
        require(canonical(summarize(totals))==canonical(entry["total"]),"daily totals differ from instruments")
