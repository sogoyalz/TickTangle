"""Prospective calendar and blind scoring over generated HDF5 inputs only."""
import sys
import tempfile
from copy import deepcopy
from argparse import Namespace
from datetime import date
from pathlib import Path
from unittest.mock import patch

from check_warsaw_quote_misses import order_rows, write_stock, DAY
import warsaw_three_map as study
import warsaw_retrospective as retro
import warsaw_quote_misses as prior
from lock_maps import write_lock



def reject(reason,fn,*args):
    try:
        fn(*args)
    except ValueError as exc:
        assert reason in str(exc),str(exc)
        return
    raise AssertionError("accepted "+reason)


def challenges(args,plan,result,day):
    from warsaw_validation import transitions
    # Each pair alone could describe two disjoint misses on two versions.
    # Three mutually disjoint singletons cannot coexist on just two versions.
    impossible = dict(eligible=2,intrinsic=0)
    for method in study.METHODS:
        impossible[method+"_recoverable"] = 1
    for a,b in study.PAIRS:
        for event in ("rescues","harms"):
            impossible[a+"_vs_"+b+"_"+event] = 1
    reject("joint",transitions,impossible,study.METHODS,study.PAIRS,2)
    impossible["eligible"] = 3
    transitions(impossible,study.METHODS,study.PAIRS,2)
    dates = [day]
    fixed,_,maps = study.prepare(args)
    maps[2]["interference"]["KGHM"] ^= 1
    with patch.object(study.replay,"replay",side_effect=AssertionError("read evaluation")):
        reject("assignments",study.evaluate,args,fixed,dates,maps)
    key = "symbol_ascending/300/2"
    data = deepcopy(result["sessions"])
    del data[str(day)]["comparisons"][key]
    reject("setting",study.paired_summary,data,dates)
    reject("calendar",study.paired_summary,result["sessions"],dates+[date(2017,1,24)])
    for bad in (-1,True,1.5):
        data = deepcopy(result["sessions"])
        data[str(day)]["comparisons"][key]["symbols"]["KGHM"]["eligible"] = bad
        reject("invalid count",study.paired_summary,data,dates)
    data = deepcopy(result["sessions"])
    data[str(day)]["comparisons"][key]["total"]["hash_latency_ns"] += 1
    reject("daily totals",study.paired_summary,data,dates)
    data = deepcopy(result["sessions"])
    symbol = data[str(day)]["comparisons"][key]["symbols"]["KGHM"]
    symbol["interference_vs_cpu_rescues"] += 10
    symbol["interference_vs_cpu_harms"] += 10
    reject("paired transition",study.paired_summary,data,dates)
    # An evaluation day with an identical workload to training is withheld.
    duplicate = next(iter(plan["training_streams"].values()))
    with patch.object(study,"projection",return_value=duplicate):
        invalid = study.evaluate(args,*study.prepare(args))
        assert invalid["effects_per_10000"] is None
        assert "repeated modeled session" in invalid["sessions"][str(day)]["reason"]
    compare = study.compare
    def drift(*params):
        out = compare(*params)
        args.calendar.write_bytes(b"{}")
        return out
    original = args.calendar.read_bytes()
    with patch.object(study,"compare",side_effect=drift):
        invalid = study.evaluate(args,*study.prepare(args))
        assert invalid["binding_error"] and invalid["effects_per_10000"] is None
        assert invalid["sessions"][str(day)]["status"]=="valid"
    args.calendar.write_bytes(original)

def exercise(root, exe):
    s = study.source
    day = date(2017, 1, 23)
    files = {}
    for i, name in enumerate(s.ORDER_FILES, 1):
        sessions = {}
        for d in study.TRAIN + retro.EXPLORED + [day]:
            rows = order_rows(i)
            rows["time"] += s.midnight_ns(d)-s.midnight_ns(DAY)
            rows["time"][4:8] += d.day
            sessions[d] = rows
        files[name] = i, write_stock(root, name, sessions)[1]
    with patch.dict(s.ORDER_FILES, files):
        args = Namespace(command="freeze", executable=exe, data=root, training_ledger=root/"train",
                         calendar=root/"calendar")
        assert study.common_dates(root) == study.TRAIN+retro.EXPLORED+[day]
        calendar = dict(schema=1, scope="warsaw_three_map", authorization_reference="synthetic",
                        exposure_review_reference="synthetic", evaluation_dates=[str(day)], excluded_dates=[])
        write_lock(args.calendar, calendar)
        baseline = s.fit_warsaw_maps(root, study.TRAIN)
        study.replay.replay(exe, root, study.TRAIN, args.training_ledger)
        fitted = study.interference.fit(root, baseline, baseline["lock_sha256"], args.training_ledger)
        def save(key, obj):
            setattr(args, key, root/key)
            setattr(args, key+"_pin", root/(key+".pin"))
            write_lock(root/key, obj)
            (root/(key+".pin")).write_text(obj["lock_sha256"])
        save("baseline", baseline)
        save("interference", fitted)
        with patch.object(study,"projection",return_value="0"*64):
            reject("repeated training",study.prepare,args)
        plan, _, _ = study.prepare(args)
        save("precommit", plan)
        args.command = "evaluate"
        with patch.object(study.interference, "fit", side_effect=AssertionError("refit")):
            result = study.evaluate(args, *study.prepare(args))
            assert result == study.evaluate(args, *study.prepare(args))
        assert len(result["effects_per_10000"]) == 72
        row = result["sessions"][str(day)]["comparisons"]["symbol_ascending/300/1"]["total"]
        challenges(args,plan,result,day)
        assert row["eligible"] > 0 and row["interference_vs_cpu_per_10000"] == 0
        with patch.object(study.replay, "replay", side_effect=ValueError("broken")):
            bad = study.evaluate(args, *study.prepare(args))
            assert bad["effects_per_10000"] is None and bad["sessions"][str(day)]["status"] == "invalid"
        args.ledger, args.reference = root/"past", root/"archived"
        study.replay.replay(exe, root, retro.EXPLORED, args.ledger)
        previous = prior.evaluate(root, baseline, baseline["lock_sha256"], args.ledger, stress=True)
        write_lock(args.reference, previous)
        with patch.object(study.interference, "fit", side_effect=AssertionError("refit")):
            check = retro.retrospective(args)
            assert check["previously_explored"] and len(check["effects_per_10000"]) == 72
            assert check == retro.retrospective(args)
        previous["sessions"]["2017-01-16"]["comparisons"]["symbol_ascending"]["300"]["1"]["total"]["eligible"] += 1
        previous.pop("report_sha256")
        previous["report_sha256"] = retro.digest(previous)
        args.reference.write_bytes(study.canonical(previous))
        check = retro.retrospective(args)
        assert check["effects_per_10000"] is None and check["sessions"]["2017-01-16"]["status"]=="invalid"
        args.ledger = root/"later"
        study.replay.replay(exe, root, [day], args.ledger)
        try:
            retro.retrospective(args)
        except ValueError as error:
            assert "explored week" in str(error)
        else:
            raise AssertionError("retrospective accepted future session")
        for dates in ([str(DAY)], [str(day)]*2, ["2017-01-24"]):
            args.calendar.write_bytes(study.canonical(dict(calendar, evaluation_dates=dates)))
            try:
                study.prepare(args)
            except ValueError:
                continue
            raise AssertionError("accepted changed dates")


with tempfile.TemporaryDirectory() as tmp:
    exercise(Path(tmp), Path(sys.argv[1]))
