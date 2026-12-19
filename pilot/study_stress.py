"""Offline synthetic study with a closed-form reference for every comparison."""
import argparse
from collections import Counter
from datetime import date
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tests/integration"))
from replay_fixture import frame, synthetic_gzip

OPEN = 34_200_000_000_000
CLOSE = 57_600_000_000_000
TRAINED = ["AAPL"] + [f"R{i:03}" for i in range(103)]
MINUTES = (2, 18, 120, 121, 362, 378)
# Each tuple gives repetitions per block, deadline gap in ns, and the six rivals.
SCENARIOS = {
    16: (288, 500, ("R000", "R003", "R099", "NEW", "R000", "R003")),
    17: (300, 450, ("R003", "R003", "R099", "NEW", "R000", "R003")),
    18: (312, 600, ("R000", "R000", "R099", "NEW", "R000", "R003")),
}
SETTINGS = {(2,c) for c in (50,100,225,300,375,600,1000)} | {(1,300),(4,300)}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def workload(multiplier):
    check(type(multiplier) is int and 1 <= multiplier <= 10, "expected a scale from 1 to 10")
    return {day:(count*multiplier,gap,rivals) for day,(count,gap,rivals) in SCENARIOS.items()}


def archive(day, multiplier=1):
    training = day not in SCENARIOS
    names = TRAINED if training else ["NEW", *reversed(TRAINED)]
    loc = {s:i for i,s in enumerate(names,1)}
    padded = {s:s.ljust(8).encode() for s in names}
    wire = bytearray(frame(b"S",0,0,b"O"))
    for name in names:
        wire.extend(frame(b"R",loc[name],1,padded[name]+bytes(20)))
        wire.extend(frame(b"H",loc[name],1,padded[name]+b"T     "))
    wire.extend(frame(b"S",0,OPEN,b"Q"))
    serial = 0

    def add(name,t,side,price):
        nonlocal serial
        serial += 1
        fields = struct.pack(">QcI8sI",serial,side,10,padded[name],price)
        wire.extend(frame(b"A",loc[name],t,fields))
        return serial

    def replace(key,t,price):
        nonlocal serial
        serial += 1
        wire.extend(frame(b"U",loc["AAPL"],t,struct.pack(">QQII",key,serial,10,price)))
        return serial

    if training:
        # Equal work implies round-robin CPU owners in sorted name order.
        for i,name in enumerate(names):
            t = OPEN + i*100000 + day
            add(name,t,b"B",100)
            add(name,t,b"S",120)
            for k in (1,2,3):
                add(name,t+3000*k,b"B",100+k)
    else:
        periods,gap,rivals = workload(multiplier)[day]
        for block,(minute,rival) in enumerate(zip(MINUTES,rivals)):
            start = OPEN + minute*60*10**9
            if block==0:
                bid = add("AAPL",start-3000,b"B",100)
                add("AAPL",start-3000,b"S",120)
            else:
                # Censor the previous episode, retain the initialized book.
                wire.extend(frame(b"Q",loc["AAPL"],start-6000,bytes(8)+padded["AAPL"]+bytes(12)+b"O"))
                bid = replace(bid,start-3000,100)
            for i in range(periods):
                t = start + 10000*i
                add(rival,t,b"B",80)
                bid = replace(bid,t,101)
                bid = replace(bid,t+gap,100)
    wire.extend(frame(b"S",0,CLOSE,b"M"))
    wire.extend(frame(b"S",0,CLOSE+1,b"C"))
    return bytes(wire)


def generate(folder, multiplier=1):
    folder.mkdir(mode=0o700)
    sessions = {}
    for day in (8,9,10,11,12,*SCENARIOS):
        label = date(2025,12,day)
        wire = archive(day, multiplier)
        raw = synthetic_gzip(wire)
        path = folder/label.strftime("S%m%d%y-v50.txt.gz")
        path.write_bytes(raw)
        sessions[str(label)] = dict(provider="artificial",authorization="synthetic",
                                    file=path.name,source_id=str(label),sha256=sha(raw),
                                    stream_sha256=sha(wire))
    path = folder/"inventory.json"
    path.write_text(json.dumps(dict(schema=1,scope="synthetic",sessions=sessions),sort_keys=True))
    return path


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def owner(name,arm,workers):
    if arm=="cpu" and name in TRAINED:
        return TRAINED.index(name)%workers
    return int(sha(f"1729:XNAS:{name}".encode())[:16],16)%workers


def reference(periods,gap,rival,workers,cost,universe=None):
    # Each period starts idle. Only the first change can expire. A tied
    # competing add costs exactly one extra service time on the same worker.
    delays = {arm:cost if (universe is None or rival in universe) and
              owner(rival,arm,workers)==owner("AAPL",arm,workers) else 0 for arm in ("hash","cpu")}
    a,b = (cost < gap <= cost+delays[k] for k in ("hash","cpu"))
    result = Counter(eligible=2*periods-1,censored=1,intrinsic=periods*int(cost>=gap),
                   hash_p=periods*int(a),cpu_p=periods*int(b),net=periods*(int(a)-int(b)),
                   rescues=periods*int(a and not b),harms=periods*int(b and not a))
    result["lifetime_ns"] = periods*gap+(periods-1)*(10000-gap)
    for arm,delay in delays.items():
        # A second update can inherit backlog. The final such update is censored.
        first = cost+delay
        second = max(first,gap)+cost
        inherited = second-(max(cost,gap)+cost)
        result[arm+"_delay_ns"] = periods*delay+(periods-1)*inherited
        result[arm+"_lost_ns"] = periods*(min(first,gap)-min(cost,gap))+(periods-1)*inherited
        result[arm+"_useful_ns"] = periods*max(gap-first,0)+(periods-1)*(10000-second)
        result[arm+"_expired"] = result["intrinsic"]+result[arm+"_p"]
    return result


def verify(report,lock,multiplier=1):
    check(lock["top_100"]==TRAINED[:100], "training rank or tie-break changed")
    check(set(report)=={f"{w}/{c}" for w,c in SETTINGS}, "incomplete study")
    comparisons = 0
    for w,c in sorted(SETTINGS):
        cell = report[f"{w}/{c}"]
        for arm in ("cpu","hash"):
            expected = {name:owner(name,arm,w) for name in TRAINED}
            check(lock["fits"][str(w)]["fit"]["maps"][arm]==expected,"unexpected frozen map")
        daily = []
        pooled = Counter()
        omissions = {width:[] for width in (1,5,15)}
        for day,(n,gap,rivals) in workload(multiplier).items():
            actual = cell["days"][str(date(2025,12,day))]
            check(actual["status"]=="valid", "invalid generated session")
            blocks = {minute:reference(n,gap,rival,w,c) for minute,rival in zip(MINUTES,rivals)}
            total = Counter()
            for counts in blocks.values():
                total.update(counts)
            def equal(row,expected):
                check(all(row[k]==v for k,v in expected.items()), f"wrong totals on day {day} at {w}/{c}")
            pooled.update(total)
            equal(actual["total"],total)
            equal(actual["symbols"]["AAPL"],total)
            for period,minutes in zip(("early","middle","late"),(MINUTES[:2],MINUTES[2:4],MINUTES[4:])):
                segment = Counter()
                for minute in minutes:
                    segment.update(blocks[minute])
                equal(actual["strata"][period],segment)
            effect = Fraction(10000*total["net"],total["eligible"])
            daily.append(effect)
            for width in omissions:
                for index in sorted({minute//width for minute in MINUTES}):
                    omitted = Counter()
                    for minute,counts in blocks.items():
                        if minute//width==index:
                            omitted.update(counts)
                    equal(actual["blocks"][f"{width}/{index}"],omitted)
                    reduced = Fraction(10000*(total["net"]-omitted["net"]),total["eligible"]-omitted["eligible"])
                    omissions[width].append(reduced-effect)
            if (w,c)==(2,300):
                for arm in ("hash","cpu"):
                    for level,universe in (("targets",set()),("training_top_plus_targets",TRAINED[:100]),("full",None)):
                        expected = sum(reference(n,gap,r,w,c,universe)[arm+"_p"] for r in rivals)
                        row = actual["universe"][arm][level]
                        extra = sum(n for r in rivals if universe is None or r in universe)
                        check(row["jobs"]==12*n+7+extra and row["recoverable"]==expected
                              and row["intrinsic"]==0 and row["eligible"]==total["eligible"],
                              "incorrect nested service exposure or misses")
                    tails = actual["timings"][arm]["barriers"]["wait_ns"]
                    # One sixth or more of changes wait for a rival. At larger
                    # scales at least 100 observations also support the p99 tail.
                    expected_p99 = 300 if total["eligible"] >= 10000 else None
                    check(tails["episodes"]==6 and tails["p95"]==300 and tails["p99"]==expected_p99,
                          "incorrect timing support")
            comparisons += 1
        summary = cell["summary"]
        equal(summary["exposure_weighted"],pooled)
        check(summary["exposure_weighted"]["net_per_10000"]==10000*pooled["net"]/pooled["eligible"],
              "wrong exposure-weighted effect")
        check(summary["equal_day_per_10000"]==float(sum(daily)/3),"wrong equal-day effect")
        for width,changes in omissions.items():
            limits = [float((sum(daily)+x)/3) for x in (min(changes),max(changes))]
            check(summary["omit_one_block_range"][str(width)]==limits,"wrong leave-one-block range")
    primary = report["2/300"]["summary"]
    check(primary["fairness"] is True and primary["practical_pass"] is False,
          "a large daily loss must prevent a positive decision")
    return dict(comparisons=comparisons,eligible=primary["exposure_weighted"]["eligible"],
                fairness=primary["fairness"],practical_pass=primary["practical_pass"])


def check_tables(folder,pin):
    path = folder/"report_manifest.json"
    manifest = json.loads(path.read_bytes())
    report_pin = manifest.pop("report_sha256")
    encoded = json.dumps(manifest,sort_keys=True,separators=(",",":")).encode("ascii")
    check(report_pin==sha(encoded) and manifest["evaluation_sha256"]==pin
          and manifest["scope"]=="synthetic" and manifest["diagnostic"] is False,
          "mismatched study report")
    observed = {p.name:sha(p.read_bytes()) for p in folder.iterdir() if p!=path}
    check(manifest["files"]==observed and "REPORT.md" in observed,"report files changed")
    return report_pin


def run(exe,output,multiplier=1):
    workload(multiplier)
    output.mkdir(mode=0o700)
    try:
        generator = sha(Path(__file__).read_bytes())
        inventory = generate(output/"data", multiplier)
        inputs = {p.name:sha(p.read_bytes()) for p in inventory.parent.iterdir()}
        def command(*args):
            return subprocess.check_output([sys.executable,"-B",ROOT/"python/analysis/study.py",*args],
                                           text=True).strip()
        shared = ["--executable",exe,"--inventory",inventory]
        frozen,evaluation = output/"fit",output/"run"
        pin = command("freeze",frozen,*shared)
        result = command("evaluate",evaluation,*shared,"--frozen",frozen,"--pin",pin)
        command("verify",frozen,"--pin",pin)
        command("verify",evaluation,"--pin",result,"--frozen",frozen,"--freeze-pin",pin)
        stats = verify(json.loads((evaluation/"paired.json").read_bytes()),
                       json.loads((frozen/"owners.json").read_bytes()), multiplier)
        stats["period_multiplier"] = multiplier
        command("render",output/"tables","--frozen",evaluation,"--pin",result,
                "--development",frozen,"--freeze-pin",pin)
        report_pin = check_tables(output/"tables",result)
        check(inputs=={p.name:sha(p.read_bytes()) for p in inventory.parent.iterdir()},
              "generated inputs changed during run")
        check(generator==sha(Path(__file__).read_bytes()),"generator changed during run")
        stats.update(scope="synthetic",freeze_sha256=pin,evaluation_sha256=result,
                     generator_sha256=generator,report_sha256=report_pin,inventory_sha256=inputs["inventory.json"])
        (output/"verified.json").write_text(json.dumps(stats,sort_keys=True)+"\n")
        print(f"Verified {stats['comparisons']} synthetic comparisons across {stats['eligible']} primary versions.")
    except Exception as error:
        (output/"failure.json").write_text(json.dumps(dict(status="incomplete",reason=str(error)))+"\n")
        raise


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--period-multiplier",type=int,choices=range(1,11),default=1,
                        help="scale evaluation bursts, keeping the training workload fixed")
    args = parser.parse_args()
    run(args.executable.resolve(),args.output,args.period_multiplier)
