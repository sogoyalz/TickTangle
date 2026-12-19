"""Private descriptive report for the frozen paired model. No hardware inference."""
import csv
import hashlib
import re
from collections import defaultdict
from pathlib import Path

from figures import render
from lock_maps import digest, write_lock
from market_baseline_lock import DEVELOPMENT_DATES, PROTOCOL_SHA256, TARGETS
from paired import ARMS, pool, rates, summarize, zero
from receipt import MASKS, require

PRIMARY = "2/300"
LEVELS = ("targets", "training_top_plus_targets", "full")
QUANTILES = ("p50", "p95", "p99", "p99.9", "p99.99")


def check_counts(row, cost):
    raw = {k: row[k] for k in zero()}
    require(all(type(v) is int and v >= 0 for v in raw.values()), "negative or noninteger count")
    n, intrinsic = row["eligible"], row["intrinsic"]
    require(intrinsic <= n and row["lifetime_ns"] >= n, "invalid exposure")
    both = row["hash_p"] - row["rescues"]
    require(both >= 0 and both == row["cpu_p"] - row["harms"]
            and both + row["rescues"] + row["harms"] <= n - intrinsic, "impossible paired transitions")
    for arm in ARMS:
        lost = row[arm+"_lost_ns"]
        useful = row[arm+"_useful_ns"]
        on_time = n - row[arm+"_expired"]
        delay = row[arm+"_delay_ns"]
        # An on-time completion leaves at least one integer ns. Every
        # recoverable expiry lost at least one ns of isolated useful time.
        require(row[arm+"_p"] <= lost <= delay and useful >= on_time
                and (on_time > 0 or useful == 0)
                and (row[arm+"_expired"] or delay == lost)
                and lost+useful+intrinsic+(n-intrinsic)*cost <= row["lifetime_ns"]
                and (n or not (delay or row["lifetime_ns"])), "impossible useful or lost time")
    require(row["hash_lost_ns"]+row["hash_useful_ns"] == row["cpu_lost_ns"]+row["cpu_useful_ns"],
            "inconsistent isolated useful time")
    require(digest(rates(raw)) == digest(row), "changed derived rate")


def check_blocks(day, market):
    # Reconstruct the wider partitions from the finest observations. Negative
    # synthetic offsets must use floor division, just like the replay.
    partitions = {1:{}, 5:{}, 15:{}}
    for name, row in day["blocks"].items():
        require(re.fullmatch(r"(1|5|15)/(0|-?[1-9][0-9]*)", name), "invalid time block")
        width,index = map(int, name.split("/"))
        require(not market or 0 <= index < 390//width, "out-of-session market block")
        require(row["eligible"]+row["censored"] > 0, "empty recorded block")
        partitions[width][index] = row
    strata = defaultdict(list)
    larger = {5:defaultdict(list), 15:defaultdict(list)}
    for minute, row in partitions[1].items():
        strata["early" if minute < 30 else "middle" if minute < 360 else "late"].append(row)
        for width, grouping in larger.items():
            grouping[minute//width].append(row)
    for actual, grouped in [(day["strata"], strata), *((partitions[w],g) for w,g in larger.items())]:
        require(set(actual)==set(grouped) and all(
            digest(actual[k])==digest(pool(rows)) for k,rows in grouped.items()),
            "inconsistent block or stratum")


def check_day(day, primary, cost, market):
    total = day["total"]
    require(set(day)=={"status","total","symbols","strata","blocks","timings","exclusions"}
            | ({"universe"} if primary else set()), "unexpected daily fields")
    check_counts(total, cost)
    require((total["eligible"] > 0) == (day["status"] == "valid"), "wrong exposure status")
    require(all(re.fullmatch(r"[ -~]{1,8}", name) and not name.endswith(" ")
                for name in day["symbols"]), "incorrect instrument name")
    locates = set()
    for name, count in day["exclusions"].items():
        locate, _, reason = name.partition("/")
        require(re.fullmatch(r"[1-9][0-9]{0,4}", locate) and int(locate)<=65535
                and reason in MASKS[:-1] and type(count) is int and count>0, "invalid exclusion")
        locates.add(locate)
    require(len(locates)==len(day["symbols"]) and all(
        day["exclusions"].get(loc+"/session_end")==1 for loc in locates), "missing terminal mask")
    groups = [day["symbols"], day["strata"]]
    require(set(day["strata"]) <= {"early","middle","late"}, "unknown stratum")
    for width in (1,5,15):
        groups.append({k:v for k,v in day["blocks"].items() if k.startswith(f"{width}/")})
    require(sum(map(len,groups[2:])) == len(day["blocks"]), "unknown block width")
    for group in groups:
        for row in group.values():
            check_counts(row, cost)
        require(all(sum(r[k] for r in group.values()) == total[k] for k in zero()), "unbalanced subtotal")
    check_blocks(day,market)
    require(set(day["timings"]) == set(ARMS), "wrong timing arms")
    for arm in ARMS:
        require(set(day["timings"][arm])=={"jobs","barriers"}, "incorrect timing populations")
        for population in ("jobs","barriers"):
            values = day["timings"][arm][population]
            require(set(values)=={"wait_ns","latency_ns"}, "incorrect timing metrics")
            for metric in ("wait_ns","latency_ns"):
                row = values[metric]
                require(set(row)=={"n","episodes",*QUANTILES}, "unexpected timing fields")
                n, groups_n = row["n"], row["episodes"]
                require(type(n) is int and type(groups_n) is int and 0 <= groups_n <= n and
                        (n == 0) == (groups_n == 0), "invalid timing population")
                require(n == day["timings"]["hash"][population]["wait_ns"]["n"], "timing exposure differs")
                if population == "barriers":
                    require(n == total["eligible"] and groups_n ==
                            day["timings"]["hash"]["barriers"]["wait_ns"]["episodes"],
                            "barrier exposure differs")
                else:
                    require(n >= total["eligible"]+total["censored"], "too few jobs for versions")
                last = 0
                for key, q in zip(QUANTILES,(5000,9500,9900,9990,9999)):
                    available = n > 0 if q == 5000 else n*(10000-q) >= 100*10000 and groups_n >= 2
                    if available:
                        require(type(row[key]) is int and row[key] >= last, "invalid quantile")
                        last = row[key]
                    else:
                        require(row[key] is None, "unqualified quantile")
            wait, latency = values["wait_ns"], values["latency_ns"]
            require(wait["episodes"]==latency["episodes"] and all(
                latency[q] == (None if wait[q] is None else wait[q]+cost) for q in QUANTILES),
                "unreconciled paired cell: timing does not match fixed cost")
    if primary:
        universe = day["universe"]
        require(set(universe)=={*ARMS,"absent_targets"} and
                universe["absent_targets"]==sorted(set(TARGETS)-day["symbols"].keys()),
                "incorrect absent targets")
        targets = [day["symbols"][name] for name in TARGETS if name in day["symbols"]]
        eligible = sum(row["eligible"] for row in targets)
        intrinsic = sum(row["intrinsic"] for row in targets)
        for arm in ARMS:
            require(set(universe[arm])==set(LEVELS), "missing or unexpected nested population")
            full = universe[arm]["full"]
            require(full["jobs"]==day["timings"][arm]["jobs"]["wait_ns"]["n"] and
                    full["recoverable"]==sum(row[arm+"_p"] for row in targets),
                    "full workload differs from timing or target ledger")
            last_jobs = eligible + sum(row["censored"] for row in targets)
            last_p = 0
            for level in LEVELS:
                u = universe[arm][level]
                require(set(u)=={"eligible","intrinsic","recoverable","jobs"} and
                        all(type(value) is int and value>=0 for value in u.values()),
                        "invalid nested workload counts")
                require((u["eligible"],u["intrinsic"]) == (eligible,intrinsic)
                        and last_jobs <= u["jobs"] == universe["hash"][level]["jobs"]
                        and last_p <= u["recoverable"] <= u["eligible"]-u["intrinsic"],
                        "inconsistent nested workload")
                last_jobs, last_p = u["jobs"], u["recoverable"]


def cells(day):
    yield day["total"]
    for group in ("symbols","strata","blocks"):
        for name in sorted(day[group]):
            yield day[group][name]


def single_worker(day):
    require(day["timings"]["hash"]==day["timings"]["cpu"], "single worker timing mismatch")
    for row in cells(day):
        require(not row["rescues"] and not row["harms"] and all(
            row["hash_"+field]==row["cpu_"+field] for field in
            ("p","lost_ns","delay_ns","useful_ns")), "single worker mismatch")


def cost_order(before, after):
    # Increasing a fixed cost on the same queues can only move a finish later.
    # Recoverable counts alone need not be monotone as misses become intrinsic.
    for a,b in zip(cells(before),cells(after)):
        require(a["intrinsic"]<=b["intrinsic"] and all(
            a[m+"_expired"]<=b[m+"_expired"] and a[m+"_useful_ns"]>=b[m+"_useful_ns"]
            for m in ARMS), "inconsistent cost sensitivity")
    for m in ARMS:
        for population in ("jobs","barriers"):
            a = before["timings"][m][population]["wait_ns"]
            b = after["timings"][m][population]["wait_ns"]
            require(a["episodes"]>=b["episodes"] and all(
                b[q] is None or (a[q] is not None and a[q]<=b[q]) for q in QUANTILES),
                "inconsistent wait sensitivity")


def validate(report, record, dates, settings):
    cfg = record["config"]
    require(record["kind"] == "evaluation" and "configuration" not in record["attempts"],
            "evaluation with stable configuration required")
    require(cfg["protocol_sha256"] == PROTOCOL_SHA256 and cfg["training"] == list(map(str,DEVELOPMENT_DATES))
            and cfg["seed"] == 1729 and list(cfg["arms"]) == list(ARMS), "wrong protocol or assignments")
    require(cfg["evaluation"] == dates and digest(cfg["settings"]) == digest(settings)
            and cfg["inventory"]["scope"] in ("synthetic","nasdaq_v1")
            and set(report) == {f"{w}/{c}" for w,c in settings}, "incomplete or changed study design")
    attempts = record["attempts"]
    require(set(dates) <= attempts.keys(), "missing daily attempt")
    require(set(attempts)==set(dates) | {d+"/"+k for d in dates if attempts[d]["status"]=="valid"
                                         for k in report}, "extra or missing comparison attempt")
    populations, intrinsic = {}, {}
    for key, data in report.items():
        workers,cost = map(int,key.split("/"))
        require(set(data)=={"days","summary"} and set(data["days"]) == set(dates), "missing session row")
        for date, day in data["days"].items():
            attempt = attempts[date] if attempts[date]["status"] != "valid" else attempts[date+"/"+key]
            require(attempt == {k:day[k] for k in ("status","reason") if k in day},
                    "attempt disagrees with paired ledger")
            if day["status"] in ("valid","zero_exposure"):
                check_day(day, key == PRIMARY, cost, cfg["inventory"]["scope"]=="nasdaq_v1")
                identity = (day["exclusions"], day["timings"]["hash"]["jobs"]["wait_ns"]["n"],
                            day["timings"]["hash"]["barriers"]["wait_ns"]["episodes"],
                            [{s:(v["eligible"],v["censored"],v["lifetime_ns"])
                              for s,v in day[group].items()} for group in ("symbols","strata","blocks")])
                require(populations.setdefault(date,identity) == identity, "different exposure across settings")
                if cost == 300:
                    own = [(v["intrinsic"], v["hash_lost_ns"]+v["hash_useful_ns"]) for v in cells(day)]
                    require(intrinsic.setdefault(date,own)==own, "different own-symbol outcomes")
                if workers == 1:
                    single_worker(day)
            else:
                require(set(day)=={"status","reason"} and day["status"] in ("invalid","infrastructure_failure")
                        and isinstance(day["reason"],str) and day["reason"].strip(),
                        "unexplained failure")
        expected = summarize(data["days"], dates, primary=key == PRIMARY)
        require(digest(data["summary"]) == digest(expected), "summary disagrees with daily observations")
    require(record["valid"] == all(t["summary"] is not None for t in report.values()), "wrong validity flag")
    for date in dates:
        previous = None
        for w,c in sorted(settings):
            if w != 2:
                continue
            day = report[f"{w}/{c}"]["days"][date]
            if day["status"] in ("valid","zero_exposure"):
                if previous is not None:
                    cost_order(previous,day)
                previous = day


def table(folder, name, fields, rows):
    with (folder/name).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        for row in rows:
            require(len(row) == len(fields), "incomplete report row")
            writer.writerow(row)


def text_cell(value):
    # Quote spreadsheet formula prefixes in untrusted symbol names and error text.
    return "'"+value if value.lstrip().startswith(("=","+","-","@")) else value


def detail_tables(folder, primary, scope):
    days, summary = primary["days"], primary["summary"]
    fields = list(rates(zero()))
    def counts(row):
        return [row[k] for k in fields]
    table(folder,"instruments.csv",["day","symbol","present",*fields],
          ([date,text_cell(symbol),int(symbol in rows),*(counts(rows[symbol]) if symbol in rows else [None]*len(fields))]
           for date,rows in [*((d,v["symbols"]) for d,v in days.items()),("pooled",summary["symbols"])]
           for symbol in sorted(summary["symbols"])))
    table(folder,"exclusions.csv",["date","daily_locate","reason","events"],
          ([date,*key.split("/",1),n] for date,day in days.items() for key,n in day["exclusions"].items()))
    table(folder,"segments.csv",["date","stratum",*fields],
          ([date,s,*counts(day["strata"].get(s,rates(zero())))]
           for date,day in days.items() for s in ("early","middle","late")))
    def blocks():
        for date,day in days.items():
            for width in (1,5,15):
                existing = {int(k.split("/")[1]):v for k,v in day["blocks"].items() if k.startswith(f"{width}/")}
                # Artificial sessions may use times before the regular-hours anchor.
                grid = set(range(390//width)) if scope == "nasdaq_v1" else set()
                require(not grid or set(existing) <= grid, "out-of-session market block")
                for i in sorted(grid | set(existing)):
                    start = i*width
                    label = ("outside" if not 0 <= start < 390 else "early" if start < 30 else
                             "middle" if start < 360 else "late")
                    yield [date,width,start,label,*counts(existing.get(i,rates(zero())))]
    table(folder,"blocks.csv",["date","width_min","start_min_from_open","stratum",*fields],blocks())
    table(folder,"universe.csv",["date","arm","population","jobs","eligible","intrinsic","recoverable","absent_targets"],
          ([date,arm,key,*[day["universe"][arm][key][k] for k in ("jobs","eligible","intrinsic","recoverable")],
            " ".join(day["universe"]["absent_targets"])] for date,day in days.items() for arm in ARMS for key in LEVELS))
    timing, ranges = [], []
    for arm in ARMS:
        for pop in ("jobs","barriers"):
            for metric in ("wait_ns","latency_ns"):
                values = []
                for date,day in days.items():
                    r = day["timings"][arm][pop][metric]
                    timing.append([date,arm,pop,metric,r["n"],r["episodes"],*[r[k] for k in QUANTILES]])
                    values.append(r)
                for q in QUANTILES:
                    xs = [v[q] for v in values if v[q] is not None]
                    complete = len(xs) == len(days)
                    ranges.append([arm,pop,metric,q,len(xs),min(xs) if complete else None,max(xs) if complete else None])
    table(folder,"timings.csv",["date","arm","population","metric","n","groups",*QUANTILES],timing)
    table(folder,"timing_ranges.csv",["arm","population","metric","quantile","days_available","min_ns","max_ns"],ranges)


def narrative(folder, report, scope, settings):
    summary = report[PRIMARY]["summary"]
    total = summary["exposure_weighted"]
    synthetic = scope == "synthetic"
    def display(x):
        return str(x) if type(x) is int else "unavailable" if x is None else f"{x:.6g}"
    def outcome(x):
        return {None:"unavailable",False:"failed",True:"passed"}[x]
    def interval(pair):
        return "unavailable" if pair is None else " to ".join(map(display,pair))
    with (folder/"REPORT.md").open("x", encoding="utf-8") as stream:
        def say(s):
            print(s,file=stream)
        say("# "+("Synthetic FIFO rehearsal" if synthetic else "Historical Nasdaq FIFO simulation"))
        say("\n"+("Generated inputs exercise the analysis. The dates are fixture labels. No market inference is supported."
                   if synthetic else "Descriptive simulation of the three specified sessions. Generalization remains untested."))
        say("\n## CPU-balanced placement versus stable hash\n")
        say("Both assignments use two workers and an assumed 300 ns per update. Training uses December 8–12, 2025. "
            "A version expires if the worker finishes at or after the next price change. "
            "A miss is recoverable if processing the instrument alone would have met the deadline.")
        say("\n|Session|Eligible|Censored|Intrinsic|Hash recoverable|CPU recoverable|Rescues|Harms|Net per 10,000|")
        say("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for day,r in [*((d,v["total"]) for d,v in report[PRIMARY]["days"].items()),("Pooled",total)]:
            say("|"+day+"|"+"|".join(display(r[k]) for k in
                ("eligible","censored","intrinsic","hash_p","cpu_p","rescues","harms","net_per_10000"))+"|")
        say(f'\nThe equal-day mean is **{display(summary["equal_day_per_10000"])} per 10,000**. '
            f'The daily range is {interval(summary["daily_range"])}. Positive values favor CPU. '
            f'The pooled row weights by exposure. The pooled relative reduction is {display(total["relative_reduction"])} '
            '(fraction of hash recoverable misses). A zero net can include both rescues and harms.')
        say(f'\nThe descriptive practical rule is {outcome(summary["practical_pass"])}. '
            'It requires a mean gain of at least one per 10,000, two positive days and no daily loss above one per 10,000. '
            f'The instrument safeguard is {outcome(summary["fairness"])}. '
            'It requires at least one instrument with 10,000 pooled eligible versions. No qualifying instrument may lose more than five per 10,000. '
            'No significance test or market-wide confidence interval is supported by three sessions.')
        say("\n## Sensitivities\n")
        say("|Workers|Cost (ns)|Role|Intrinsic|Hash recoverable|CPU recoverable|Equal day per 10,000|Pooled per 10,000|")
        say("|---:|---:|---|---:|---:|---:|---:|---:|")
        for w,c in settings:
            s = report[f"{w}/{c}"]["summary"]
            r = s["exposure_weighted"]
            role = "primary" if (w,c)==(2,300) else "overload" if c>=600 else "worker count" if w!=2 else "cost"
            say(f'|{w}|{c}|{role}|{r["intrinsic"]}|{r["hash_p"]}|{r["cpu_p"]}|'
                f'{display(s["equal_day_per_10000"])}|{display(r["net_per_10000"])}|')
        say("\nThe equal-day range after dropping one populated block while retaining every date is shown below. "
            "These checks reuse the same observations. They cannot replace the primary contrast.\n")
        for width in ("1","5","15"):
            say(f'* {width} min — {interval(summary["omit_one_block_range"][width])} per 10,000')
        say("\n## Evidence and limits\n")
        say("See [all settings](daily.csv), [daily metrics](metrics.csv), [instrument exposure](instruments.csv), "
            "[exclusion events](exclusions.csv), [strata](segments.csv), [blocks](blocks.csv), "
            "[nested workloads](universe.csv), [timings](timings.csv) and [daily ranges](timing_ranges.csv). "
            "Detailed tables use the primary setting. Synthetic tables retain only observed blocks. Missing symbols and suppressed tails have blank cells. "
            "Tails require at least 100 observations beyond the quantile and two busy periods or episodes. "
            "Ranges require all dates. Blocks are anchored at 09:30 ET. Synthetic clocks can precede this anchor.")
        say("\nThe model does not establish native latency, calibration, trading value or profitability. "
            "Hardware transfer, optimizer promotion and alternative feeds are outside this comparison.")


def export(folder, report, record, dates, settings, diagnostic=False):
    validate(report,record,dates,settings)
    require(diagnostic != record["valid"], "use diagnose only for incomplete evaluations")
    scope = record["config"]["inventory"]["scope"]
    if diagnostic:
        folder.mkdir(mode=0o700)
        table(folder,"attempts.csv",["scope","workers/ns","date","status","reason","eligible","rescues","harms"],
              ([scope,key,date,row["status"],text_cell(row.get("reason","")),
                *[row.get("total",{}).get(k) for k in ("eligible","rescues","harms")]]
               for key,setting in report.items() for date,row in setting["days"].items()))
    else:
        render(report,scope,folder)
        fields = list(rates(zero()))
        table(folder,"metrics.csv",["scope","workers/ns","day",*fields],
              ([scope,key,date,*[row[k] for k in fields]] for key,setting in report.items()
               for date,row in [*((d,v["total"]) for d,v in setting["days"].items()),
                                ("pooled",setting["summary"]["exposure_weighted"])]))
        detail_tables(folder,report[PRIMARY],scope)
        narrative(folder,report,scope,settings)
    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()
    body = dict(schema=1,scope=scope,diagnostic=diagnostic,evaluation_sha256=record["manifest_sha256"],
                renderer={n:sha(Path(__file__).with_name(n)) for n in ("study_report.py","figures.py","paired.py")},
                files={p.name:sha(p) for p in folder.iterdir()})
    write_lock(folder/"report_manifest.json",dict(body,report_sha256=digest(body)),private=True)
