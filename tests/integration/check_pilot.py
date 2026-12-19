"""Exercise the isolated development route with generated two-day calendars only."""
from collections import Counter
import csv
import gzip
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"pilot"))
import rehearse_traffic as fixture
import development as pilot
import traffic
from queue_scoring import Job, fifo_completions
from baselines import stable_owner
from receipt import validated

load = pilot.study.load


def thresholds():
    def day(n,p,minutes=2):
        return {f"2/{c}/hash":dict(eligible=n,recoverable=p,minutes=minutes,candidates=p)
                for c in traffic.COSTS}
    assert traffic.assess([day(50000,10),day(50000,90)])["adjacent_floor"]
    for bad in (day(49999,10),day(50000,9),day(50000,10,1),day(950001,10)):
        assert not traffic.assess([bad,day(50000,90)])["adjacent_floor"]
    no = day(50000,90)
    no["2/100/hash"]["recoverable"] = 0
    assert not traffic.assess([day(50000,10),no])["adjacent_floor"]
    assert traffic.threshold({1:99,2:1})==2 and traffic.threshold({1:100,2:1})==1
    assert traffic.threshold({}) is None


def scalar(day, samples, maps):
    # The right-edge update must be used for the deadline but excluded from exposure.
    with validated(samples/"development.tsv") as (meta,db):
        jobs = list(db.execute("select id,loc,t from job order by id"))
        seen = list(traffic.queues(db,meta,maps,chunk_size=1))
        assert len(seen)==24 and len({r[0] for r in seen})==24
        assert all(traffic.window(row[2]) is not None for row in seen)
        names = meta["symbols"]
        first = seen[0]
        assert first[2]==traffic.WINDOWS["10:00"]
        assert first[3]==first[4]==first[2]+400
        assert first[5][300]==first[2]+300 and first[6][2,300][0]==first[2]+1199
        assert sum(row[4] in [t+traffic.SPAN for t in traffic.WINDOWS.values()] for row in seen)==3
        labels = {k:deadline or 0 for k,deadline in db.execute("select id,deadline from version")}
        for key,loc,t,later,deadline,_,_ in seen:
            assert later==next((u for _,s,u in jobs if s==loc and u>t),0)
            assert deadline==labels.get(key,-1)
    assignments = load(day/"assignments.json")
    totals = load(day/"totals.json")
    for w in (1,2,4):
        for idx,m in enumerate(("hash","count","peak")):
            owners = assignments[str(w)][m]
            if "NEW" in owners:
                assert owners["NEW"]==stable_owner("NEW",1729,w)
            for c in (50,100,300,600,1000):
                work = [Job(names[loc],t,c) for _,loc,t in jobs]
                ends = dict(zip((j[0] for j in jobs),fifo_completions(work,owners)))
                n = expired = intrinsic = upper = 0
                for key,_,_,later,deadline,own,shared in seen:
                    q = ends[key]
                    assert q.shared_finish==shared[w,c][idx] and q.isolated_finish==own[c]
                    upper += int(later>0 and q.shared_finish>=later and q.shared_finish>q.isolated_finish)
                    if deadline>0:
                        n += 1
                        expired += q.shared_finish>=deadline
                        intrinsic += q.isolated_finish>=deadline
                r = totals[f"{w}/{c}/{m}"]
                assert (n,expired,intrinsic,expired-intrinsic,upper)==tuple(
                    r[k] for k in ("eligible","expired","intrinsic","recoverable","candidates"))
                assert r["recoverable"]<=r["candidates"] and r["censored"]==1
    with gzip.open(day/"versions.csv.gz","rt") as f:
        rows = list(csv.DictReader(f))
        assert len(rows)==21*3*5
        versions = rows
    with (day/"summary.csv").open() as f:
        rows = list(csv.DictReader(f))
        assert len(rows)==135
        for r in rows:
            assert int(r["expired"])==int(r["intrinsic"])+int(r["recoverable"])
            deltas = sorted(int(v[r["method"]+"_finish_ns"])-int(v["isolated_finish_ns"])
                            for v in versions if v["deadline_ns"] and v["workers"]==r["workers"]
                            and v["cost_ns"]==r["cost"] and v["window"]==r["window"])
            assert int(r["p50_added_ns"])==deltas[(len(deltas)-1)//2] and r["p95_added_ns"]==""
    with (day/"lifetimes.csv").open() as f:
        rows = list(csv.DictReader(f))
        for label in traffic.WINDOWS:
            lifetimes = sorted(deadline-t for _,_,t,_,deadline,_,_ in seen
                               if deadline>0 and traffic.window(t)==label)
            histogram = Counter(lifetimes)
            assert [(int(r["lifetime_ns"]),int(r["frequency"]),int(r["cumulative"]),int(r["eligible"]))
                    for r in rows if r["window"]==label] == [
                        (t,n,sum(u<=t for u in lifetimes),len(lifetimes)) for t,n in histogram.items()]
    with gzip.open(day/"buckets.csv.gz","rt") as f:
        buckets = list(csv.DictReader(f))
        for width in traffic.WIDTHS:
            assert sum(int(r["work_ns"]) for r in buckets if int(r["width_ns"])==width)==sum(
                300 for _,_,t in jobs if traffic.window(t))
    for p in day.glob("*.svg"):
        ElementTree.parse(p)
    assert len(load(day/"overlap.json"))==60
    assert all(len(row["shifted"])==19 for row in load(day/"overlap.json"))
    assert len(load(day/"witnesses.json"))==9
    assert totals["2/300/hash"]["recoverable"]==9 and totals["2/300/hash"]["intrinsic"]==3
    assert totals["2/600/hash"]["candidates"]>0 and totals["2/600/hash"]["recoverable"]==0


def interventions():
    # Two equal-cost rival jobs at t=0 followed by a target at t=1.
    # Either deletion rescues at deadline 7. At equality (6) neither does.
    with sqlite3.connect(":memory:") as db:
        db.execute("create table job(id integer primary key,loc,t)")
        db.executemany("insert into job values(?,?,?)",[(1,2,0),(2,3,0),(3,1,1)])
        for deadline in (7,6):
            witness = dict(first=1,id=3,cost=3,loc=1,own=4,shared=9,deadline=deadline)
            rows = traffic.witness_removals(db,{1:0,2:0,3:0},{1:"A",2:"B",3:"C"},[witness])
            assert [r["rival"] for r in rows]==["B","C"]
            assert [r["without_rival_ns"] for r in rows]==[6,6]
            assert sum(r["rescued"] for r in rows)==(2 if deadline==7 else 0)
            assert sum(r["saved_ns"] for r in rows)==6>9-4
        # Twelve tied rivals, an intervening job assigned elsewhere and a
        # repeated rival. Report the selection limit without truncating work.
        db.execute("delete from job")
        db.executemany("insert into job values(?,?,0)",enumerate([*range(2,14),14,13,1],1))
        names = {k:f"S{k:02}" for k in range(1,15)}
        rows = traffic.witness_removals(db,{k:int(k==14) for k in names},names,
               [dict(first=1,id=15,cost=1,loc=1,own=1,shared=14,deadline=13)])
        assert len(rows)==10 and all(r["rivals_present"]==12 for r in rows)
        assert rows[0]["rival"]=="S13" and rows[0]["rescued"]==1
        assert [r["rival"] for r in rows[1:]]==[names[i] for i in range(2,11)]
        assert all(r["rescued"]==0 and r["without_rival_ns"]==13 for r in rows[1:])


def edge_service():
    start = traffic.WINDOWS["10:00"]
    end = start+traffic.SPAN
    c = 300
    # A prior job finishes at the cut and a second prior job occupies the
    # first 300 ns. Two more arrive immediately before the right cut.
    arrivals = [start-300,start-300,start,end-1,end-1,end]
    for size in (1,2,3,6):
        census = Counter()
        ready = 0
        for i in range(0,len(arrivals),size):
            chunk = traffic.np.asarray(arrivals[i:i+size])
            finishes = traffic.finishes(chunk,c,ready)
            ready = int(finishes[-1])
            traffic.service_prefix(census,(1,"hash",c,0),chunk,finishes,c)
        row, = traffic.service_rows(census,"10:00",1,"hash",c)
        assert (row["arrivals"],row["completions"],row["pending_start"],row["pending_end"])==(3,2,1,2)
        assert (row["remaining_start_ns"],row["remaining_end_ns"],row["busy_ns"])==(300,599,601)
        assert row["offered_load"]==900/traffic.SPAN and row["utilization"]==601/traffic.SPAN


def rejected(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("accepted altered pilot")


def challenges(base,one,two,pin,report):
    training = base/"training/sample"
    second = base/"comparison/sample"
    prior = (base/"freeze",pin,training,one)
    args = (second,two,*prior)
    assert pilot.linked(base/"first",report,*args)["stage"]=="compare"
    rejected(pilot.linked,base/"first",report,second,two)
    rejected(pilot.linked,base/"first",report,second,one,*prior)
    rejected(pilot.linked,base/"first",report,second,two,*prior[:-1],"0"*64)
    def rehash(folder,record):
        record.pop("manifest_sha256")
        record["files"] = pilot.outputs(folder,True)
        new_pin = pilot.digest(record)
        (folder/"manifest.json").write_text(json.dumps(dict(record,manifest_sha256=new_pin)))
        return new_pin
    for case in ("extra","missing","day","identity","schema","stage","versions","summary","totals",
                 "map","witness","screen","service","removal","paired","figure","exposure","training"):
        folder = base/("changed-"+case)
        shutil.copytree(base/"first",folder)
        record = load(folder/"manifest.json")
        if case=="extra":
            (folder/"extra").touch()
        elif case=="missing":
            (folder/"lifetimes.csv").unlink()
        elif case=="identity":
            record["source"]["file"]="S121825-v50.txt.gz"
        elif case in ("schema","day","stage"):
            record[case] = {"schema":True,"day":"2025-12-16","stage":"bad"}[case]
        elif case in ("versions","summary","service","removal","paired","figure","exposure"):
            target = {"versions":"versions.csv.gz","summary":"summary.csv","service":"utilization.csv",
                      "removal":"removals.csv","paired":"paired.csv","figure":"intrinsic.svg",
                      "exposure":"exposure.csv"}[case]
            path = folder/target
            path.write_bytes(path.read_bytes()[:40])
        elif case=="training":
            record["training_totals"]["2/300/hash"]["minutes"]=99
        else:
            path = folder/{"map":"assignments.json","witness":"witnesses.json",
                           "screen":"screen.json","totals":"totals.json"}[case]
            data = load(path)
            if case=="map":
                data["2"]["hash"]["AAPL"] ^= 1
            elif case=="witness":
                data[0]["own"]=data[0]["shared"]
            elif case=="screen":
                data["status"]="calibration_review_only"
            else:
                data["2/300/hash"]["eligible"]+=1
            path.write_text(json.dumps(data))
        rejected(pilot.verify,folder,rehash(folder,record))
    # An in-range alternative owner and a plausible earlier busy boundary
    # cannot be reconstructed from the comparison ledger alone.
    for case in ("count","boundary","bucket","tail"):
        folder = base/("linked-"+case)
        shutil.copytree(base/"first",folder)
        if case=="count":
            path = folder/"assignments.json"
            data = load(path)
            data["2"]["count"]["AAPL"] ^= 1
            path.write_bytes(pilot.study.canonical(data)+b"\n")
        elif case=="boundary":
            path = folder/"witnesses.json"
            data = load(path)
            data[0]["first"]-=1
            path.write_bytes(pilot.study.canonical(data)+b"\n")
            path = folder/"removals.csv"
            values = list(csv.reader(path.read_text().splitlines()))
            values[1][4]=str(data[0]["first"])
            with path.open("w",newline="") as out:
                csv.writer(out).writerows(values)
        elif case=="bucket":
            (folder/"buckets.csv.gz").write_bytes(gzip.compress(b""))
        else:
            path = folder/"summary.csv"
            values = list(csv.reader(path.read_text().splitlines()))
            values[1][values[0].index("p99_added_ns")]="1"
            with path.open("w",newline="") as out:
                csv.writer(out).writerows(values)
        new_pin=rehash(folder,load(folder/"manifest.json"))
        rejected(pilot.linked,folder,new_pin,*args)
    broken = base/"bad-sample"
    shutil.copytree(training,broken)
    record = load(broken/"capacity.json")
    record.pop("report_sha256")
    record["native_scratch_bytes"]+=1
    changed = pilot.digest(record)
    (broken/"capacity.json").write_text(json.dumps(dict(record,report_sha256=changed)))
    rejected(pilot.linked,base/"freeze",pin,broken,changed)
    failed = pilot.run("freeze",base/"invalid-sizing",broken,changed)
    assert failed["status"]=="invalid" and "sizing report" in failed["reason"]
    with patch.object(pilot,"sample",side_effect=AssertionError("premature sample access")) as opened:
        failed = pilot.run("compare",base/"no-training",second,two,prior[0],pin)
        opened.assert_not_called()
        assert failed["status"]=="invalid"


def exercise(base,exe):
    one,two,pin,report = fixture.exercise(exe,base)
    challenges(base,one,two,pin,report)
    train = base/"freeze"
    second = base/"comparison/sample"
    maps = load(train/"lock.json")["maps"]
    assert all("NEW" not in v["hash"] for v in maps.values())
    scalar(train,base/"training/sample",maps)
    scalar(base/"first",second,maps)
    assert load(base/"first/screen.json")["status"]=="insufficient_exposure"
    assert load(base/"first/session.json")["unseen"]==["NEW"]
    assert pilot.verify(base/"repeat",report)["day"]==pilot.SECOND

    def fail(name, source, sample_pin, freeze_pin=pin):
        failed = pilot.run("compare",base/name,source,sample_pin,train,freeze_pin,base/"training/sample",one)
        assert failed["status"]=="invalid" and "screen.json" not in failed["files"]
        return failed["reason"]
    with patch.object(pilot,"sample",side_effect=AssertionError("sample opened before lock")):
        assert "manifest" in fail("invalid-pin",second,two,"0"*64)
    assert "session" in fail("wrong-day",base/"training/sample",one)
    assert "sizing pin" in fail("wrong-sample-pin",second,one)
    # Relabel and alter a non-job session-end timestamp. The archive and
    # decompressed digests change but the projected event stream is identical.
    wire = bytearray(fixture.archive())
    wire[-2] += 1
    duplicate = fixture.generate(base/"duplicate",exe,pilot.SECOND,bytes(wire))
    assert "event stream" in fail("relabeled",base/"duplicate/sample",duplicate)
    # A valid session without the predefined targets has no rate or empirical CDF.
    other = fixture.archive(True).replace(b"AAPL    ",b"AAAA    ").replace(b"SPY     ",b"BBB     ")
    absent = fixture.generate(base/"absent",exe,pilot.SECOND,other)
    output = base/"no-target"
    record = pilot.run("compare",output,base/"absent/sample",absent,train,pin,base/"training/sample",one)
    pilot.verify(output,record["manifest_sha256"])
    pilot.linked(output,record["manifest_sha256"],base/"absent/sample",absent,train,pin,base/"training/sample",one)
    assert len(record["absent"])==len(traffic.TARGETS)
    assert all(r["eligible"]==0 and r["recoverable_per_10000"] is None
               for r in load(output/"totals.json").values())
    assert len((output/"lifetimes.csv").read_text().splitlines())==1
    original_decision = pilot.decision
    def substitute(*args):
        original_decision(*args)
        (args[0]/"totals.json").write_text("{}")
    with patch.object(pilot,"decision",side_effect=substitute):
        bad = pilot.run("compare",base/"replaced",second,two,train,pin,base/"training/sample",one)
        assert bad["status"]=="invalid" and "before finalization" in bad["reason"]
    (train/"lock.json").write_text("{}")
    assert "output changed" in fail("tampered",second,two)


if __name__=="__main__":
    thresholds()
    interventions()
    edge_service()
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp)/"synthetic",Path(sys.argv[1]))
