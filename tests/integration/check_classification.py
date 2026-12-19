"""Exhaust the five margin classes and recount the large generated fixture by hand formulas."""
from collections import Counter
import csv
from itertools import product
from pathlib import Path
import sys
import sqlite3

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"pilot"))
import classification as model
from study_stress import SETTINGS, SCENARIOS, owner


def boundaries():
    assert list(map(model.period,(36_000*10**9-1,36_000*10**9,55_800*10**9-1,55_800*10**9)))==[
        "early","middle","middle","late"]
    for epsilon,finish,own in product(range(6),range(1,16),range(1,16)):
        if own>finish:
            try:
                model.classify(own,finish,8,epsilon)
            except ValueError:
                continue
            raise AssertionError("accepted impossible time")
        band,row = model.classify(own,finish,8,epsilon)
        possibilities = {finish+k>=8 for k in range(-epsilon,epsilon+1)}
        assert row["shared_ambiguous"]==int(len(possibilities)>1)
        assert row["delay_ns"]==finish-own and row["own_equal"]==(own==8)
        assert row["intrinsic"]==(own>=8) and row["expired"]==(finish>=8)
        assert row["recoverable"]==row["expired"]-row["intrinsic"]
        assert (band=="equal")==bool(finish==8)
        assert band.startswith("clear")==bool(abs(finish-8)>epsilon)
        assert band.endswith("before")==bool(finish<8)
    for invalid in (-1,True,1.5):
        try:
            model.classify(1,2,3,invalid)
        except ValueError:
            continue
        raise AssertionError("invalid epsilon")


def constructed():
    """Force nonempty cells, including ±epsilon and exact equality, in every stratum."""
    db = sqlite3.connect(":memory:")
    db.executescript("create table job(id,t,own,f);create table version(id,deadline);")
    expected = {"strata":{},"timings":{"hash":{"jobs":{"wait_ns":{"n":21}}}}}
    for i,(p,start) in enumerate(zip(("early","middle","late"),(34200,36000,55800))):
        for k,delta in enumerate((-3,-2,0,2,3,None,None)):
            t = start*10**9+k*100
            key = i*7+k
            own = t+(10 if k==3 else 5)
            db.execute("insert into job values (?,?,?,?)",(key,t,own,t+10+(delta or 0)))
            if k!=6:
                db.execute("insert into version values (?,?)",(key,t+10 if k!=5 else None))
        expected["strata"][p] = dict(eligible=5,censored=1,intrinsic=1,hash_p=2,hash_expired=3,hash_delay_ns=20)
    result = model.audit(db,expected,"hash",2)
    assert len(result)==15
    for (p,b),row in result.items():
        assert row["eligible"]==1
        assert row["intrinsic"]==(b=="near_after")
        assert row["recoverable"]==(b in ("equal","clear_after"))
        assert row["shared_ambiguous"]==(b in ("near_before","equal"))
    for sql,reason in ((None,"segment identity"),("update job set f=t where id=6","job dominance")):
        if sql:
            db.execute(sql)
        else:
            expected["strata"]["late"]["hash_delay_ns"] -= 1
        try:
            model.audit(db,expected,"hash",2)
        except ValueError as exc:
            assert reason in str(exc)
        else:
            raise AssertionError("accepted "+reason)
    db.close()


def reference(periods,gap,rivals,workers,cost,arm,e):
    rows = {k:Counter() for k in ("clear_before","near_before","equal","near_after","clear_after")}
    for rival in rivals:
        collision = owner(rival,arm,workers)==owner("AAPL",arm,workers)
        first = (1+int(collision))*cost
        # The second version in the final period has no successor in this block.
        for own,finish,deadline,n in ((cost,first,gap,periods),
                                       (max(cost,gap)+cost,max(first,gap)+cost,10000,periods-1)):
            if finish==deadline:
                band = "equal"
            else:
                prefix = "near_" if deadline-e<=finish<=deadline+e else "clear_"
                band = prefix+("before" if finish<deadline else "after")
            intrinsic = n if own>=deadline else 0
            expired = n if finish>=deadline else 0
            rows[band].update(dict(eligible=n,expired=expired,intrinsic=intrinsic,recoverable=expired-intrinsic,
                delay_ns=n*(finish-own),own_equal=n*(own==deadline),own_near=n*(deadline-e<=own<=deadline+e),
                shared_ambiguous=n*(deadline-e<=finish<deadline+e)))
    return rows


def verify(folder,pin):
    proof = model.study.load(folder/"classification.json",pin)
    e = proof["epsilon_ns"]
    assert proof["scope"]=="synthetic_model_diagnostic" and type(e) is int and e>=0
    path = folder/"classification.csv"
    assert model.study.sha(path)==proof["table_sha256"]
    expected = {}
    for d,(periods,gap,rivals) in SCENARIOS.items():
        for (w,c),arm,(i,stratum) in product(SETTINGS,("hash","cpu"),enumerate(("early","middle","late"))):
            for band,row in reference(periods,gap,rivals[2*i:2*i+2],w,c,arm,e).items():
                expected[f"2025-12-{d}",w,c,arm,stratum,band]=row
    assert len(expected)==proof["rows"]==810
    seen = Counter()
    with path.open(newline="") as stream:
        for r in csv.DictReader(stream):
            key = (r["day"],int(r["workers"]),int(r["cost_ns"]),r["arm"],r["stratum"],r["margin_band"])
            ref = expected.pop(key)
            assert int(r["epsilon_ns"])==e
            assert all(int(r[k])==ref[k] for k in model.FIELDS),key
            seen[r["margin_band"]]+=ref["eligible"]
    assert not expected and seen["equal"]>0 and sum(seen.values())==10782*18
    print("810 exact cells across 54 arm-days",dict(seen))


if __name__=="__main__":
    boundaries()
    constructed()
    assert len(sys.argv)>=3 and len(sys.argv)%2==1
    for path,pin in zip(sys.argv[1::2],sys.argv[2::2]):
        verify(Path(path),pin)
