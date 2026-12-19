"""Generated five-pair replay with an independent rational-time and FIFO reference."""
import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import merge_samples as merge


def require(ok, message):
    if not ok:
        raise ValueError(message)


def generated(folder, fine):
    """Two episodes with explicit barrier rows. Times are picoseconds after 09:30."""
    folder.mkdir(mode=0o700)
    records = []
    for i,symbol in enumerate(merge.TICKERS):
        gap = (601000,300001,300000,299999,1)[i] if fine else (601000,301000,300000,299000,1000)[i]
        # At 1 us a tied change reverts. The last update at 2 us is the barrier.
        # The 10 us cross censors the second version. Resume starts a new baseline.
        sequence = [(0,1,100),(1000000,1,101),(1000000,1,100),(2000000,1,101),
                    (2000000,1,101),(2000000+gap,1,102),(10000000,6,102),
                    (11000000,7,-1),(12000000,1,103),(13000000,7,1),
                    (14000000,1,104),(15000000,1,105),(17000000,1,106)]
        prefix = symbol+"_2012-06-21_34200000_57600000"
        msg,book = [],[]
        for row,(delta,event,price) in enumerate(sequence,1):
            fraction = f"{delta:012d}".rstrip("0")
            literal = "34200"+("."+fraction if fraction else "")
            exact = Fraction(literal)*10**12
            require(exact.denominator==1,"nonintegral reference tick")
            records.append((int(exact),symbol,row))
            bid = price if event==1 else 102
            msg.append(f"{literal},{event},{row},10,{price},1")
            book.append(",".join(str(x) for level in range(10) for x in (130+level,10,bid-level,10)))
        for suffix,rows in (("message",msg),("orderbook",book)):
            newline = "\r\n" if i%2 else "\n"
            (folder/(prefix+"_"+suffix+"_10.csv")).write_bytes((newline.join(rows)+newline).encode("ascii"))
    return records


def reference(records, reverse=False):
    names = sorted({s for _,s,_ in records},reverse=reverse)
    order = sorted(records,key=lambda r:(r[0],names.index(r[1]),r[2]))
    sha = hashlib.sha256()
    # Independent calculation by contiguous suffix workload. A FIFO completion
    # is the latest of every suffix's arrival plus the service for that suffix.
    def finish(prefix):
        return max(t+(len(prefix)-i)*300000 for i,(t,_,_) in enumerate(prefix))
    stamps = {(s,i):t for t,s,i in order}
    totals = {}
    for j,(t,s,i) in enumerate(order):
        sha.update(f"{t},{s},{i}\n".encode("ascii"))
        if i not in (5,12):
            continue
        prefix = order[:j+1]
        shared = finish(prefix)
        own = finish([r for r in prefix if r[1]==s])
        deadline = stamps[s,i+1]
        summary = totals.setdefault(s,Counter())
        summary.update(scored=1,expired=int(shared>=deadline),intrinsic=int(own>=deadline),
                       isolation_recoverable=int(own<deadline<=shared))
    return sha.hexdigest(),totals


def exercise(root,fine):
    directory = root/"csv"
    records = generated(directory,fine)
    def invoke(*args):
        return subprocess.run([sys.executable,"-B",Path(merge.__file__),directory,*args],
                              capture_output=True,text=True,timeout=30)
    strict = invoke()
    (root/"strict.stderr").write_text(strict.stderr)
    if fine:
        require(strict.returncode==1 and not strict.stdout and "at most 9" in strict.stderr,
                "v1 returned output on excess precision")
    else:
        require(strict.returncode==0,strict.stderr)
        ns = json.loads(strict.stdout)
        require(ns["time_unit"]=="ns","strict unit")
        (root/"strict.json").write_text(strict.stdout)
    orders = invoke("--picosecond-literals")
    scored = invoke("--picosecond-literals","--score-service-ns","300")
    require(orders.returncode==scored.returncode==0,orders.stderr+scored.stderr)
    both,queue = json.loads(orders.stdout),json.loads(scored.stdout)
    sha,expected = reference(records)
    reverse,_ = reference(records,True)
    require(both["order_sha256"]==dict(ticker_ascending=sha,ticker_descending=reverse)
            and sha!=reverse and queue["order_sha256"]==sha,"ticker priorities or source rows differ")
    sources = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
    require(len(sources)==10 and sources==both["source_sha256"]==queue["source_sha256"],"source mismatch")
    require(queue["time_unit"]==both["time_unit"]=="ps" and both["rows"]==65
            and both["timestamp_groups"]==15 and both["cross_symbol_tie_groups"]==10
            and both["rows_in_cross_symbol_ties"]==60,"unexpected tie census")
    for symbol,counters in expected.items():
        r = both["symbols"][symbol]
        times = {i:t for t,s,i in records if s==symbol}
        gap = times[6]-times[5]
        require(r["rows"]==13 and r["versions_created"]==4 and r["versions_censored"]==2 and
                r["versions_with_successor"]==2 and r["min_lifetime_ticks"]==gap and
                r["max_lifetime_ticks"]==2000000 and r["sum_lifetimes_ticks"]==gap+2000000,
                "baseline, censor or lifetime mismatch")
        if not fine:
            require(ns["symbols"][symbol]["sum_lifetimes_ticks"]*1000==r["sum_lifetimes_ticks"],
                    "exact nanosecond conversion failed")
        probe = queue["symbols"][symbol]["queue_checks"]
        require(probe["shared"]==counters and probe["dedicated"]==dict(scored=2,intrinsic=counters["intrinsic"],
                expired=counters["intrinsic"],isolation_recoverable=0),"wrong barrier or FIFO score")
    (root/"orders.json").write_text(orders.stdout)
    (root/"queue.json").write_text(scored.stdout)
    return dict(scope="generated",strict="rejected_precision" if fine else "exact",
                ps_orders=both["order_sha256"],queue=queue["queue_checks"])


def rehearse(root):
    root.mkdir(mode=0o700)
    summary = {}
    try:
        for label in ("nanosecond","picosecond"):
            directory = root/label
            directory.mkdir(mode=0o700)
            summary[label] = exercise(directory,label=="picosecond")
        summary["outputs"] = {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in sorted(root.rglob("*")) if p.is_file()}
        data = (json.dumps(summary,indent=2,sort_keys=True)+"\n").encode()
        (root/"verified.json").write_bytes(data)
        return hashlib.sha256(data).hexdigest()
    except Exception as exc:
        (root/"failure.txt").write_text(str(exc)+"\n")
        raise


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    print(rehearse(parser.parse_args().output))
