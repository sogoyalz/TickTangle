"""Compare initialized, interleaved synthetic sessions to an offline scan-book oracle."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import sys

from replay_fixture import frame
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"python/oracle"))
from order_book import Order, ScanBook

NAMES = {1:b"ALFA    ", 3:b"BETA    ", 4:b"GAMMA   "}
COST = 7


class Session:
    def __init__(self):
        self.frames = []
        self.books = {k:ScanBook() for k in NAMES}
        self.observations = defaultdict(list)
        self.jobs = []
        self.serial = 0
        self.messages = Counter()
        self.masks = Counter()
        self.halted = set()

    def send(self, kind, loc, t, fields):
        self.frames.append(frame(kind, loc, t, fields))
        self.messages[kind.decode()] += 1

    def boundary(self, loc, t, reason):
        self.observations[loc].append((t, len(self.frames), reason))
        self.masks[loc,reason] += 1

    def add(self, loc, t, side, price, qty=20, attributed=False):
        self.serial += 1
        order = Order(self.serial, side, price, qty)
        self.books[loc].add(order)
        fields = struct.pack(">QcI8sI", order.order_id, side.encode(), qty, NAMES[loc], price)
        self.observe(b"F" if attributed else b"A", loc, t, fields + (b"TEST" if attributed else b""))

    def change(self, rng, loc, t):
        book = self.books[loc]
        orders = book.snapshot()[0]
        kind = rng.choice("AFECXDU")
        if not orders or kind in "AF":
            self.add(loc, t, rng.choice("BS"), rng.randint(96, 109), rng.randint(1, 20), kind=="F")
            return
        old = rng.choice(orders)
        key = old.order_id
        qty = rng.randint(1, old.shares_qty)
        if kind=="U":
            self.serial += 1
            price = rng.randint(95, 110)
            fields = struct.pack(">QQII", key, self.serial, qty, price)
            book.replace(key, self.serial, price, qty)
        elif kind=="D":
            fields = struct.pack(">Q", key)
            book.delete(key)
        elif kind=="X":
            fields = struct.pack(">QI", key, qty)
            book.cancel(key, qty)
        else:
            fields = struct.pack(">QIQ", key, qty, len(self.frames))
            if kind=="C":
                fields += struct.pack(">cI", b"N", 105)
            book.execute(key, qty)
        self.observe(kind.encode(), loc, t, fields)

    def observe(self, kind, loc, t, fields):
        self.send(kind, loc, t, fields)
        self.jobs.append((len(self.frames),loc,kind.decode(),t))
        if t<100 or loc in self.halted:
            self.masks[loc,"nontrading"] += 1
            return
        _, bids, asks = self.books[loc].snapshot()
        if not bids or not asks:
            self.boundary(loc,t,"missing_side")
        elif not bids[0][0] or not asks[0][0]:
            self.boundary(loc,t,"zero_price")
        elif bids[0][0] >= asks[0][0]:
            self.boundary(loc,t,"locked_or_crossed")
        else:
            self.observations[loc].append((t,len(self.frames),(bids[0][0],asks[0][0])))

    def versions(self):
        # Scan each finished episode offline. The last update at each time wins.
        # A boundary at the same instant discards that uncommitted group.
        for loc, observations in self.observations.items():
            groups = {}
            for t,key,value in observations:
                if isinstance(value,tuple):
                    groups[t] = (key,value)
                    continue
                groups.pop(t,None)
                changes = []
                previous = None
                for when,(ordinal,pair) in groups.items():
                    if previous is not None and pair!=previous:
                        changes.append((ordinal,when,*pair))
                    previous = pair
                for i,change in enumerate(changes):
                    successor = (*changes[i+1][:2],"-") if i+1<len(changes) else ("-","-",value)
                    yield loc,*change,*successor
                groups.clear()
            assert not groups

    def expected(self):
        rows = defaultdict(list)
        def put(tag,*fields):
            rows[tag].append(tuple(map(str,fields)))
        put("config",COST,2,"locate_mod_workers","exchange_ns_reject_inversions","ordinal_ties","full_session")
        for kind,count in self.messages.items():
            put("message",kind,count)
        for loc,name in NAMES.items():
            put("owner",loc,loc%2,name.decode())
        for (loc,reason),count in self.masks.items():
            put("exclusion",loc,reason,count)
        shared,isolated,ends = Counter(),Counter(),{}
        for key,loc,kind,t in self.jobs:
            worker = loc%2
            start,own = max(shared[worker],t),max(isolated[loc],t)
            shared[worker],isolated[loc] = start+COST,own+COST
            ends[key] = start+COST,own+COST
            put("job",key,loc,kind,worker,t,start,start+COST,own,own+COST)
        counts = Counter()
        for version in self.versions():
            put("version",*version)
            loc,key,t,_,_,next_id,deadline,reason = version
            if reason!="-":
                counts["censored"] += 1
                continue
            end,own = ends[key]
            label = "on_time" if end<deadline else "intrinsic" if own>=deadline else "isolation_recoverable"
            counts[label] += 1
            put("score",loc,key,next_id,deadline-t,end,int(end>=deadline),own,end-own,label)
        intrinsic = counts["intrinsic"]
        recoverable = counts["isolation_recoverable"]
        put("totals",len(self.frames),len(NAMES),len(self.jobs),len(rows["score"]),
            intrinsic+recoverable,counts["censored"],intrinsic,recoverable)
        return rows,counts


def history(seed):
    rng = random.Random(seed)
    s = Session()
    s.send(b"S",0,0,b"O")
    for loc,stock in NAMES.items():
        s.send(b"R",loc,1+loc*10,stock+bytes(20))
        s.send(b"H",loc,2+loc*10,stock+b"T     ")
        s.add(loc,3+loc*10,"B",100)
        s.add(loc,4+loc*10,"S",108)
    s.send(b"S",0,100,b"Q")
    for offset,t in enumerate((101,105,116,132)):
        for loc in NAMES:
            s.add(loc,t,"B",100+offset)
        s.add(1,t,"B",95)
    s.send(b"h",3,133,NAMES[3]+b"BH")
    s.send(b"h",4,134,NAMES[4]+b"QH")
    s.halted.add(4)
    s.boundary(4,134,"nontrading")
    s.add(4,135,"B",104)
    s.send(b"h",4,136,NAMES[4]+b"QT")
    s.halted.clear()
    t = 137
    for i in range(120):
        t += rng.choice((0,0,1,7,19,41))
        loc = rng.choice(tuple(NAMES))
        s.change(rng,loc,t)
        if i in (31,88):
            t += i%2
            s.send(b"Q",loc,t,bytes(8)+NAMES[loc]+bytes(12)+b"O")
            s.boundary(loc,t,"auction")
    s.send(b"S",0,t+5,b"M")
    for loc in NAMES:
        s.boundary(loc,t+5,"nontrading")
        s.boundary(loc,t+6,"session_end")
    s.send(b"S",0,t+6,b"C")
    return s,t+1


def invalid_cases(s,t):
    name = NAMES[1]
    add = struct.pack(">QcI8sI",s.serial+1,b"B",1,name,90)
    return [
        ("cross_stock",frame(b"Q",1,t,bytes(8)+NAMES[3]+bytes(12)+b"O"),"boundary stock"),
        ("halt_padding",frame(b"h",1,t,name[:-1]+b"\0QH"),"boundary stock"),
        ("unknown_locate",frame(b"h",9,t,name+b"QH"),"no session directory"),
        ("halt_center",frame(b"h",1,t,name+b"ZH"),"market center"),
        ("halt_action",frame(b"h",1,t,name+b"B?"),"halt action"),
        ("inversion",frame(b"A",1,1,add),"timestamp inversion"),
        ("unknown_delete",frame(b"D",1,t,struct.pack(">Q",s.serial+1)),"unknown live order"),
        ("bad_side",frame(b"A",1,t,add[:8]+b"?"+add[9:]),"order side"),
        ("bad_quantity",frame(b"A",1,t,add[:9]+bytes(4)+add[13:]),"displayed order"),
        ("mismatched_add",frame(b"A",3,t,add),"order stock"),
    ]


def check(executable,seed):
    session,t = history(seed)
    wire = b"".join(session.frames)
    def run(payload):
        return subprocess.run([executable,str(COST),"2"],input=gzip.compress(payload,mtime=0),
                              capture_output=True,timeout=30)
    result = run(wire)
    assert result.returncode==0 and not result.stderr,(seed,result.stderr[:200])
    expected,counts = session.expected()
    actual = defaultdict(list)
    for line in result.stdout.decode("ascii").splitlines():
        tag,*fields = line.split("\t")
        if tag in expected:
            actual[tag].append(tuple(fields))
    for tag,rows in expected.items():
        assert Counter(actual[tag])==Counter(rows),(seed,tag,(Counter(actual[tag])-Counter(rows)).most_common(2),
                                                   (Counter(rows)-Counter(actual[tag])).most_common(2))
    for tag in ("job","version","score"):
        assert actual[tag]==expected[tag],(seed,tag,"wrong order")
    cases = invalid_cases(session,t)
    kind,edit,reason = cases[seed%len(cases)]
    invalid = b"".join(session.frames[:-2])+edit+b"".join(session.frames[-2:])
    bad = run(invalid)
    assert bad.returncode==1 and not bad.stdout and reason in bad.stderr.decode(),(seed,kind,bad.stderr[:200])
    assert f"record {len(session.frames)-1} " in bad.stderr.decode(),(seed,bad.stderr[:200])
    return dict(seed=seed,counts=counts,edit=kind,ordinal=len(session.frames)-1,
                rejection=bad.stderr.decode().strip(),invalid_output_bytes=len(bad.stdout),
                wire_sha256=hashlib.sha256(wire).hexdigest(),invalid_sha256=hashlib.sha256(invalid).hexdigest(),
                output_sha256=hashlib.sha256(result.stdout).hexdigest(),jobs=len(session.jobs),status="matched")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable",type=Path)
    parser.add_argument("--ledger",type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    ledger = args.ledger.open("x") if args.ledger else None
    try:
        for seed in range(100):
            try:
                row = check(args.executable,seed)
            except Exception as error:
                if ledger:
                    print(json.dumps(dict(seed=seed,status="failed",reason=str(error))),file=ledger,flush=True)
                raise
            if ledger:
                print(json.dumps(row,sort_keys=True),file=ledger,flush=True)
    finally:
        if ledger:
            ledger.close()
    print("Matched 100 initialized sessions and rejected 100 invalid edits.")


if __name__=="__main__":
    main()
