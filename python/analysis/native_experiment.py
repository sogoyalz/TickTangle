"""Private synthetic development matrix. No market archive arguments are accepted."""
import argparse
import csv
import gzip
import hashlib
import json
import os
import platform
import random
import struct
import subprocess
import sys
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"placement"))
from lock_maps import write_lock
from receipt import require, validated
from replay_receipt import write_receipt

BURST = 250_000
BEGIN, END = 32*BURST, 96*BURST
OWNERS = ((0, 0, 1, 1), (0, 1, 0, 1))
STRIDES = (0, 16, 1)
MODES = tuple(product((0, 1), (0, 1), STRIDES))
CLOCK_KEYS = {"samples", "min_positive_step_ns", "median_read_pair_ns", "p99_read_pair_ns",
              "backward_reads", "cross_thread_violations", "max_cross_thread_bracket_ns"}


def fixture(staggered=False, balanced=False):
    """Every symbol changes its bid once per burst. Depth work shares that time."""
    wire = bytearray()

    def frame(kind, loc, t, fields):
        body = struct.pack(">cHH", kind, loc, 0) + t.to_bytes(6, "big") + fields
        wire.extend(struct.pack(">H", len(body))+body)

    def add(loc, t, oid, side, price):
        frame(b"A", loc, t, struct.pack(">QcI8sI", oid, side, 10, names[loc], price))

    names = {i:f"SYN{i}".ljust(8).encode() for i in range(1, 5)}
    frame(b"S", 0, 0, b"O")
    for loc, name in names.items():
        frame(b"R", loc, 0, name+bytes(20))
        frame(b"H", loc, 0, name+b"T     ")
    frame(b"S", 0, 1, b"Q")
    for loc in names:
        add(loc, 2, 100*loc, b"B", 100)
        add(loc, 2, 100*loc+1, b"S", 400)
    # Keep a successor after the measurement edge. Its actual dispatch
    # time must never enter the offline deadline test.
    for burst in range(1, 98):
        for loc in names:
            t = burst*BURST + ((loc-1)*50_000 if staggered else 0)
            first = 1000 + burst*100 + loc*20
            add(loc, t, first, b"B", 100+burst)
            for k in range(1, 11 if balanced else 17 if loc <= 2 else 5):
                add(loc, t, first+k, b"B", 90)
                frame(b"D", loc, t, struct.pack(">Q", first+k))
    frame(b"S", 0, 99*BURST, b"M")
    frame(b"S", 0, 100*BURST, b"C")
    return gzip.compress(bytes(wire), mtime=0)


def reference(path, archive, exe):
    with path.open("xb") as out:
        write_receipt(exe, archive, 300, 2, out)
    with validated(path) as (meta, db):
        require(meta["archive_sha256"] == sha(archive), "stale reference")
        jobs = list(db.execute("select id,loc,t from job where t>=? and t<? order by id",
                               (BEGIN-8*BURST, END)))
        labels = {key: deadline for key,deadline in db.execute(
            "select id,deadline from version where t>=? and t<?", (BEGIN, END))}
    require(len(jobs) == 72*84 and len(labels) == 64*4 and all(labels.values()), "bad fixture inventory")
    return jobs, labels


def order_for(pairs):
    require(2 <= pairs <= 100 and pairs%2==0, "use even pair count in [2,100]")
    order = list("01"*(pairs//2))
    random.Random(1729).shuffle(order)
    return "".join(order)


def trial(header, rows, jobs, labels, epsilon):
    require(len(header) == 18 and header[0] == "trial", "bad trial header")
    pair, position, arm, paced, null, stride = map(int, header[1:7])
    status = header[7]
    matched, planned, attempted, published, completed, elapsed, probes, warmup, origin = map(int, header[8:17])
    require((paced,null,stride) in MODES and position in (0,1) and arm in (0,1),
            "unplanned arm or order")
    require(planned == len(jobs) and 0 <= completed <= published <= attempted <= planned
            and origin == jobs[0][2] and warmup == sum(t < BEGIN for _,_,t in jobs), "bad counts or origin")
    if status == "ok":
        require(matched == 1 and completed == planned and elapsed > 0 and not header[-1], "false success")
    elif status == "ring_full":
        require(int(header[-1]) == published == completed == attempted-1, "undrained failed prefix")
    else:
        require(status in ("worker_error","invalid_timestamp","state_mismatch","missing_completion",
                           "incomplete","timestamp_capacity"), "unknown status")
    indexes = [i for i in range(attempted) if stride and jobs[i][0] % stride == 0]
    require(len(indexes) == probes, "wrong sample inventory")
    lags, service, latency, routing, wait_upper = [], [], [], [], []
    modeled, residuals, model_expired = Counter(), [], 0
    ready = Counter()
    last = late = uncertain = joined = 0
    expired_ids = []
    for i in indexes:
        row = next(rows, [])
        require(len(row) == 9 and row[0] == "probe", "short probe log")
        idx, ordinal, worker, due, attempt, publish = map(int, row[1:7])
        key, loc, t = jobs[i]
        require((idx,ordinal,worker,due) == (i,key,OWNERS[arm][loc-1],t-origin if paced else 0),
                "wrong sampled job or dispatch clock")
        require(max(last,due) <= attempt <= publish, "producer clock reversal")
        last = publish
        if i >= warmup and paced:
            lags.append(attempt-due)
        if i >= published:
            require(not any(row[7:]), "unpublished completion")
            continue
        if status != "ok":
            continue
        start, finish = map(int, row[7:])
        require(max(publish,ready[worker]) <= start <= finish <= elapsed, "impossible service timing")
        ready[worker] = finish
        if paced and not null and stride == 1:
            modeled[worker] = max(modeled[worker],due)+300
        if i < warmup:
            continue
        service.append(finish-start)
        routing.append(publish-attempt)
        wait_upper.append(start-publish)
        if paced:
            latency.append(finish-due)
        if paced and not null and stride == 1 and ordinal in labels:
            deadline = labels[ordinal]-origin
            model_expired += modeled[worker] >= deadline
            residuals.append(finish-modeled[worker])
            late += publish >= deadline
            uncertain += abs(finish-deadline) <= epsilon
            if finish >= deadline:
                expired_ids.append(ordinal)
            joined += 1
    score = status == "ok" and paced and not null and stride == 1
    if score:
        require(joined == len(labels), "missing barrier")
    return dict(pair=pair, position=position, arm=arm, paced=paced, null=null, stride=stride,
                status=status, failed_index=header[-1] or None, matched=matched, planned=planned,
                attempted=attempted, published=published, completed=completed, elapsed_ns=elapsed,
                probes=probes, jobs_per_s=planned*1e9/elapsed if status=="ok" and not paced else None,
                exploratory_lag_p99_ns=sorted(lags)[(99*len(lags)-1)//100] if lags else None,
                median_service_ns=median(service) if service else None,
                median_routing_ns=median(routing) if routing else None,
                median_wait_upper_ns=median(wait_upper) if wait_upper else None,
                model_expired=model_expired if score else None,
                median_finish_minus_model_ns=median(residuals) if score else None,
                median_total_ns=median(latency) if latency else None,
                eligible=joined if score else None, expired=len(expired_ids) if score else None,
                expired_ids=expired_ids if score else None,
                late_before_publish=late if score else None, near_deadline=uncertain if score else None)


def paired_diagnostics(trials, pairs, labels):
    """Use identical barrier IDs for both placements. Pair zero is warmup."""
    scored = {(r["pair"], r["arm"]): r for r in trials
              if r["paced"] and not r["null"] and r["stride"] == 1}
    outcomes = []
    for pair in range(1, pairs+1):
        a, b = (scored[pair, arm] for arm in range(2))
        if a["status"] != "ok" or b["status"] != "ok":
            outcomes.append(dict(pair=pair, invalid=[a["status"], b["status"]]))
            continue
        left, right = set(a["expired_ids"]), set(b["expired_ids"])
        for row, expired in ((a,left),(b,right)):
            require(row["eligible"] == len(labels) and row["expired"] == len(expired)
                    and len(row["expired_ids"]) == len(expired) and expired.issubset(labels), "bad paired IDs")
        outcomes.append(dict(pair=pair, exposure=len(labels), rescues=len(left-right),
                             harms=len(right-left), both_expired=len(left & right),
                             both_timely=len(labels)-len(left | right), net=len(left)-len(right),
                             model_net=a["model_expired"]-b["model_expired"],
                             lag_change_ns=b["exploratory_lag_p99_ns"]-a["exploratory_lag_p99_ns"]))
    return outcomes


def summarize(trials, pairs):
    order = "0"+order_for(pairs)
    grouped = {}
    for row in trials:
        key = tuple(row[k] for k in ("pair","arm","paced","null","stride"))
        require(key not in grouped, "duplicate trial")
        require(0 <= row["pair"] <= pairs and
                row["arm"] == (int(order[row["pair"]]) ^ row["position"]), "order differs from plan")
        grouped[key] = row
    for first, second in zip(trials[::2], trials[1::2]):
        require(first["position"] == 0 and second["position"] == 1 and
                all(first[k] == second[k] for k in ("pair","paced","null","stride")), "broken pair order")
    require([r["pair"] for r in trials] == sorted(r["pair"] for r in trials), "reordered launch")
    expected = {(p, a, *mode) for p in range(pairs+1) for a in (0,1) for mode in MODES}
    require(set(grouped) == expected, "missing or unexpected trial")
    gates = {}
    for arm, null in product((0,1), repeat=2):
        cells = [r for r in trials if r["arm"] == arm and r["null"] == null]
        if any(r["status"] != "ok" for r in cells):
            gates[f"{arm}/{null}"] = dict(qualified=False, reason="incomplete trial")
            continue
        rates = {s:median(r["jobs_per_s"] for r in cells if r["pair"] and not r["paced"] and r["stride"]==s)
                 for s in STRIDES}
        changes = {s:rates[s]/rates[0]-1 for s in (16,1)}
        # Fixed fixture lifetime. Never fit the budget to observed performance.
        worst = max(r["exploratory_lag_p99_ns"] for r in cells if r["pair"] and r["paced"] and r["stride"])
        gates[f"{arm}/{null}"] = dict(median_capacity=rates, change_vs_off=changes,
                                      worst_lag_ns=worst, lag_budget_ns=BURST//10,
                                      qualified=worst < BURST//10 and all(abs(x)<=.05 for x in changes.values()))
    return gates


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(build, root, pairs, staggered, capacity=8192):
    root.mkdir(mode=0o700)
    exe, clock, replay = [build/n for n in ("native_probe_matrix","native_clock_probe","replay_rows")]
    archive = root/"synthetic.gz"
    archive.write_bytes(fixture(staggered))
    identity = dict(schema=1, scope="synthetic_development", pairs=pairs, staggered=staggered,
                    capacity=capacity, seed=1729, first_arms=order_for(pairs), model_cost_ns=300,
                    probe_strides=STRIDES, owners=OWNERS, lag_budget_ns=BURST//10, max_bias=.05,
                    platform=platform.platform(), version=platform.python_version(),
                    inputs={p.name:sha(p) for p in (exe,clock,replay,archive,Path(__file__))})
    write_lock(root/"plan.json", identity, private=True)
    jobs, labels = reference(root/"reference.tsv", archive, replay)
    def launch(name, command):
        path = root/name
        with path.open("xb") as out, (root/(name+".err")).open("xb") as err:
            subprocess.run(command, check=True, stdout=out, stderr=err, timeout=300)
        return path
    probe = launch("clock.tsv", [clock])
    readings = [line.split("\t") for line in probe.read_text().splitlines()]
    require(len(readings)==len(CLOCK_KEYS) and {r[0] for r in readings}==CLOCK_KEYS, "bad clock receipt")
    info = {k:int(v) for k,v in readings}
    require(info["min_positive_step_ns"]>0 and not info["backward_reads"] and
            not info["cross_thread_violations"], "clock failed")
    epsilon = max(info["min_positive_step_ns"], info["p99_read_pair_ns"])
    raw = launch("timings.csv", [exe, archive, str(pairs), str(capacity),identity["first_arms"]])
    with raw.open(newline="") as f:
        rows = csv.reader(f, strict=True)
        trials = [trial(header, rows, jobs, labels, epsilon) for header in rows]
    gates = summarize(trials, pairs)
    report = dict(plan=identity, exploratory_pairs=paired_diagnostics(trials, pairs, labels), trials=trials, gates=gates, epsilon_ns=epsilon, clock=info,
                  all_gates_pass=all(g["qualified"] for g in gates.values()),
                  files={p.name:sha(p) for p in root.iterdir()})
    write_lock(root/"report.json", report, private=True)
    return report


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700)
    failed = False
    for name in ("aligned","staggered"):
        try:
            report = run(args.build, args.output/name, 10, name=="staggered")
            state = dict(schedule=name, status="qualified" if report["all_gates_pass"] else "withheld")
        except Exception as error:
            failed = True
            state = dict(schedule=name, status="infrastructure_failure", reason=str(error))
        with (args.output/"launches.jsonl").open("a") as out:
            print(json.dumps(state), file=out)
    if failed:
        raise SystemExit("incomplete launch retained in private folder")


if __name__ == "__main__":
    main()
