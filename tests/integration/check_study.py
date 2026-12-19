"""Two deterministic full calendars with distinct inputs and an independent signed-rate example."""
import csv
import gzip
from copy import deepcopy
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from replay_fixture import fixture
from check_placement_sensitivity import scale_archive

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"python/analysis"))
import study
import study_capacity as sizing
import receipt
from paired import rates, summarize, zero, quantiles, timings


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid manifest or pin")


def stats():
    days = {}
    for day, n, rescue, harm in zip(study.TEST, (10,1000,10000), (1,0,1), (0,2,0)):
        counts = zero()
        counts.update(eligible=n, rescues=rescue, harms=harm, hash_p=rescue, cpu_p=harm,
                      hash_expired=rescue, cpu_expired=harm, lifetime_ns=n)
        row = rates(counts)
        days[day] = dict(status="valid", total=row, symbols={"A":row}, blocks={})
    result = summarize(days, study.TEST, primary=True)
    assert result["equal_day_per_10000"] == 327 and result["exposure_weighted"]["net"] == 0
    assert result["daily_range"] == [-20,1000] and result["practical_pass"] is False
    assert summarize({}, study.TEST, primary=True) is None
    assert rates(zero())["net_per_10000"] is None
    with sqlite3.connect(":memory:") as db:
        db.execute("create table samples(x)")
        db.executemany("insert into samples values(?)", ((i,) for i in range(1,10001)))
        assert quantiles(db,"samples","x","1")["p99"] is None
        q = quantiles(db,"samples","x","x%2")
        assert q["p99"] == 9900 and q["p99.9"] is None and q["p50"] == 5000


def timing_checks():
    with sqlite3.connect(":memory:") as db:
        db.executescript("""
            create table job(id integer primary key,t,s,f,w,begin);
            create table version(id integer primary key,successor,episode);
        """)
        assert timings(db)["jobs"]["latency_ns"]["p50"] is None
        # Two workers start simultaneously, two more jobs queue. On worker
        # zero the final arrival equals the previous finish, resetting busy time.
        db.executemany("insert into job values(?,?,?,?,?,?)",
                       [(1,0,0,4,0,0),(2,0,0,4,1,0),(3,0,4,8,0,0),
                        (4,3,4,8,1,0),(5,8,8,12,0,8)])
        db.executemany("insert into version values(?,?,?)",
                       [(1,3,1),(2,4,2),(3,5,1),(4,None,2),(5,None,1)])
        statements = []
        db.set_trace_callback(statements.append)
        observed = timings(db)
        assert sum("order by" in s.lower() for s in statements)==2
        assert observed["jobs"]["wait_ns"]["episodes"]==3
        assert observed["jobs"]["latency_ns"]["p50"]==4
        assert observed["barriers"]["wait_ns"]["episodes"]==2
        assert observed["barriers"]["wait_ns"]["n"]==3
        assert observed["barriers"]["latency_ns"]["p50"]==4
        assert observed["jobs"]["latency_ns"]["p95"] is None
        # A different final cost changes the median latency but leaves waits fixed.
        db.execute("update job set f=20 where id=5")
        changed = timings(db)
        assert changed["jobs"]["wait_ns"]==observed["jobs"]["wait_ns"]
        assert changed["jobs"]["latency_ns"]["p50"]==5
        assert changed["barriers"]==observed["barriers"]


def reporting(base, rows, manifest):
    from study_report import export, validate
    folder = base/"study-tables"
    export(folder, rows, manifest, study.TEST, study.SETTINGS)
    receipt = study.load(folder/"report_manifest.json")
    assert receipt["evaluation_sha256"] == manifest["manifest_sha256"]
    pin = receipt.pop("report_sha256")
    assert study.digest(receipt) == pin
    assert receipt["files"] == {p.name:study.sha(p) for p in folder.iterdir() if p.name!="report_manifest.json"}
    assert "Synthetic FIFO rehearsal" in (folder/"REPORT.md").read_text()
    with (folder/"metrics.csv").open() as stream:
        metrics = list(csv.DictReader(stream))
        assert len(metrics)==36 and sum(m["day"]=="pooled" for m in metrics)==9
        assert all(int(m["eligible"])==(3 if m["day"]=="pooled" else 1) for m in metrics)
    with (folder/"timing_ranges.csv").open() as stream:
        tails = list(csv.DictReader(stream))
        assert len(tails)==40 and all(r["days_available"]=="0" and not r["min_ns"] and not r["max_ns"]
                                      for r in tails if r["quantile"]!="p50")
    for case in ("tail","counts","exposure","missing","decision","universe","subtotal",
                 "different_jobs","target_count","absent","nested_types","nested_full"):
        changed = deepcopy(rows)
        primary = changed["2/300"]
        day = primary["days"][study.TEST[0]]
        if case == "tail":
            day["timings"]["hash"]["jobs"]["wait_ns"]["p99"] = 123
        elif case == "counts":
            day["total"]["harms"] += 1
        elif case == "exposure":
            day["exclusions"]["1/missing_side"] = 22
        elif case == "missing":
            del changed["2/600"]
        elif case == "decision":
            primary["summary"]["practical_pass"] = True
        elif case == "different_jobs":
            for arm in ("hash","cpu"):
                day["universe"][arm]["full"]["jobs"] += 1
        elif case == "target_count":
            for arm in ("hash","cpu"):
                for level in day["universe"][arm].values():
                    level["eligible"] += 1
        elif case == "absent":
            day["universe"]["absent_targets"] = []
        elif case == "nested_types":
            day["universe"]["cpu"]["targets"]["intrinsic"] = False
        elif case == "nested_full":
            # Preserve monotonicity and the eligible bound. The target ledger must still agree.
            level = day["universe"]["cpu"]["full"]
            assert level["recoverable"]==0 and level["eligible"]==1
            level["recoverable"] = 1
        elif case == "universe":
            day["universe"]["cpu"]["full"]["recoverable"] = 99
        else:
            day["strata"] = {}
        rejects(validate, changed, manifest, study.TEST, study.SETTINGS)
    rejects(export, base/"incorrect", rows, manifest, study.TEST, study.SETTINGS, True)
    bad = deepcopy(manifest)
    bad["valid"] = False
    failed = {"status":"infrastructure_failure","reason":"missing source"}
    bad["attempts"][study.TEST[1]] = failed
    partial = deepcopy(rows)
    for k,v in partial.items():
        del bad["attempts"][study.TEST[1]+"/"+k]
        v["days"][study.TEST[1]] = failed
        v["summary"] = None
    rejects(export, base/"incorrect", partial, bad, study.TEST, study.SETTINGS)
    assert not (base/"incorrect").exists()
    diagnostic = base/"diagnostic"
    export(diagnostic, partial, bad, study.TEST, study.SETTINGS, True)
    assert {p.name for p in diagnostic.iterdir()} == {"attempts.csv","report_manifest.json"}
    with (diagnostic/"attempts.csv").open() as stream:
        attempts = list(csv.DictReader(stream))
        assert len(attempts)==27 and sum(t["reason"]=="missing source" for t in attempts)==9
    bad["attempts"]["configuration"] = failed
    rejects(validate, partial, bad, study.TEST, study.SETTINGS)
    return pin


def storage_checks(exe):
    # Distinct mount points can share a device. Replay and join are sequential.
    shared = [dict(roles=list(sizing.ROLES), free_bytes=1306)]
    row = sizing.budgets(shared,10,4,7,2,5,1)
    assert not row["any_deficit"] and row["volumes"][0]["budget_bytes"]==1306
    assert row["volumes"][0]["replay_temp_bytes"]==21
    parts = [dict(roles=[r],free_bytes=n) for r,n in zip(sizing.ROLES,(2565,25,21,18))]
    split = sizing.budgets(parts,10,4,7,2,5,2)
    assert [r["budget_bytes"] for r in split["volumes"]]==[2565,25,21,19]
    assert split["any_deficit"] and split["volumes"][-1]["available_minus_budget_bytes"]==-1
    for wrong in (parts[:3],parts+parts[:1],[dict(shared[0],free_bytes=True)]):
        rejects(sizing.budgets,wrong,10,4,7,2,5,1)
    # Unit stage lengths make the additional linked reads directly countable.
    timing = sizing.command_estimates(dict.fromkeys(sizing.STAGES,1),2)
    assert timing["additional_passes"]==dict(receipt_validations=142,file_hashes=149,timing_summaries=116)
    assert timing["sampled_stage_projection_ns"]==2*(16+3*64+56)
    assert timing["linked_sequence_projection_ns"]==2*(264+142+149+116)
    layout, path = sizing.native_layout(exe)
    assert path.is_dir() and layout["block_rows"]==32 and layout["link_bytes"]==8
    with sqlite3.connect(":memory:") as db:
        db.execute("create table version(loc)")
        for loc,n in enumerate((31,31,32,65)):
            db.executemany("insert into version values(?)",[(loc,)]*n)
        # Two nearly full tails cannot combine into an additional block.
        expected = 159*layout["job_bytes"]+3*(32*layout["version_bytes"]+8)
        assert sizing.scratch_bytes(db,159,layout)==expected


def capacity_checks(base, exe, inv):
    storage_checks(exe)
    assert sizing.workload() == dict(development_receipts=7, evaluation_receipts=57, total_receipts=64,
                                     timed_receipts=56, source_checks=8)
    # Two runs retain 128 copies at ten bytes each. At most one replay copy
    # plus one four-byte DB is staged in this model. Equality is not a deficit.
    budget = sizing.projection(10,4,1299,5,2,1)
    assert budget["retained_receipts_bytes"]==1280 and budget["modeled_temp_bytes"]==14
    assert budget["available_minus_budget_bytes"]==0 and not budget["exceeds_sampled_space"]
    large = sizing.projection(10,12,1320,0,1,2)
    assert large["budget_bytes"]==1328 and large["exceeds_sampled_space"]
    for bad in (0,-1,True,1.5):
        rejects(sizing.projection,10,12,1320,0,bad,2)
    folder = base/"sizing"
    folder.mkdir()
    source = folder/"inventory.json"
    day = study.DEV[0]
    spec = inv["sessions"][day]
    archive = folder/spec["file"]
    archive.write_bytes((base/spec["file"]).read_bytes())
    # No other archives exist beside this inventory. Neither full nor abbreviated
    # sizing inputs may cause another date to be opened.
    for name, data in (("all",inv),("single",dict(inv,sessions={day:spec}))):
        source.write_text(json.dumps(data))
        if name == "single":
            rejects(study.inventory,source)
        out = folder/name
        result = sizing.capacity(exe,source,day,out,runs=2)
        assert result["status"]=="measured" and result["authorized_to_evaluate"] is False
        assert result==study.load(out/"capacity.json")
        assert result.pop("report_sha256")==study.digest(result)
        assert result["file_sha256"]==study.sha(out/"development.tsv")
        assert result["database_bytes"] > 0 and result["scenarios"][0]["retained_receipts_bytes"]==128*result["receipt_bytes"]
        assert len(list(folder.glob("*.gz")))==1 and len(list(out.glob("*.tsv")))==1
        pin = study.digest(result)
        args = exe,source,day,out
        assert sizing.verify(*args,pin,2,0)==pin
        rejects(sizing.verify,*args,pin,1,0)
        rejects(sizing.verify,*args,"0"*64,2,0)
        rejects(sizing.verify,*args,pin,2,1)
        report = out/"capacity.json"
        saved = report.read_bytes()
        for key in ("native_scratch_bytes","linked_sequence_projection_ns","frames","volume_scenarios",
                    "database_bytes","authorized_to_evaluate","unexpected"):
            changed = deepcopy(result)
            if key=="volume_scenarios":
                changed[key][0]["volumes"][0]["budget_bytes"]+=1
            else:
                changed[key] = changed.get(key,0)+1
            new_pin = study.digest(changed)
            report.write_text(json.dumps(dict(changed,report_sha256=new_pin)))
            rejects(sizing.verify,*args,new_pin,2,0)
        report.write_bytes(saved)
        (out/"other").mkdir()
        rejects(sizing.verify,*args,pin,2,0)
        (out/"other").rmdir()
        alias = folder/(name+"-alias")
        alias.symlink_to(report.resolve())
        rejects(sizing.verify,exe,alias,day,out,pin,2,0)
        alias.unlink()
    # Keep the inventory and the consumed archive stable through finalization.
    original = study.receipt
    for action in ("inventory","archive","extra"):
        dest = folder/("drift-"+action)
        def drift(*args,**kwargs):
            original(*args,**kwargs)
            if action=="inventory":
                source.write_bytes(source.read_bytes()+b" ")
            elif action=="archive":
                archive.write_bytes(b"replaced")
            else:
                (dest/"unexpected").touch()
        with patch.object(study,"receipt",drift):
            failed = sizing.capacity(exe,source,day,dest)
        assert failed["status"]=="invalid" and failed["failed_stage"]=="finalize"
        assert "volume_scenarios" not in failed and failed==study.load(dest/"capacity.json")
        source.write_text(json.dumps(data))
        archive.write_bytes((base/spec["file"]).read_bytes())
    rejects_file = folder/"single"
    try:
        sizing.capacity(exe,source,day,rejects_file)
    except FileExistsError:
        pass
    else:
        raise AssertionError("overwrote sizing evidence")
    with patch.object(study,"inspect_source",side_effect=AssertionError("holdout access")):
        failed = sizing.capacity(exe,source,study.TEST[0],folder/"holdout")
        assert failed["status"]=="invalid" and "only frozen development" in failed["reason"]
    archive.write_bytes(b"bad archive")
    bad = sizing.capacity(exe,source,day,folder/"invalid")
    assert bad["status"]=="invalid" and bad["failed_stage"]=="inspect" and "scenarios" not in bad
    archive.unlink()
    missing = sizing.capacity(exe,source,day,folder/"missing")
    assert missing["status"]=="infrastructure_failure" and "scenarios" not in missing


def shared_corruption(base, frozen, run):
    # Two individually valid receipts can agree with each other and still
    # describe the wrong prices. The cost-independent reference must catch it.
    day = study.TEST[0]
    ref = receipt.validate_receipt(run/(day+".tsv"))
    lock = study.load(frozen/"owners.json")
    changed = base/"both-changed"
    changed.mkdir()
    for cost in (225,300):
        manifests = []
        for arm in ("hash","cpu"):
            name = f"{day}-2-{cost}-{arm}.tsv"
            valid = receipt.validate_receipt(run/name)
            assert valid["ledger_sha256"] == ref["ledger_sha256"]
            lines = (run/name).read_bytes().splitlines(keepends=True)
            for i,line in enumerate(lines):
                if line.startswith(b"version\t"):
                    values = line.split(b"\t")
                    values[5] = str(int(values[5])+1).encode()
                    lines[i] = b"\t".join(values)
            body = b"".join(lines[:-1])
            (changed/name).write_bytes(body+b"receipt_sha256\t"+hashlib.sha256(body).hexdigest().encode()+b"\n")
            meta = receipt.validate_receipt(changed/name)
            assert meta["semantic_sha256"] == ref["semantic_sha256"]
            assert meta["ledger_sha256"] != ref["ledger_sha256"]
            manifests.append(meta["population_sha256"])
        assert manifests[0] == manifests[1]
        rejects(study.reconcile_pair, changed, lock, day, {}, 2, cost, ref, False)


def linked_review(frozen, run, freeze_pin, evaluation_pin):
    # Offline verification should need no native replay or archive access.
    with patch.object(study,"receipt",side_effect=AssertionError("unexpected replay")), \
         patch.object(study,"inspect_source",side_effect=AssertionError("unexpected archive read")):
        assert study.verify(run,evaluation_pin,frozen,freeze_pin)["valid"]
        rejects(study.verify,run,evaluation_pin,frozen,"0"*64)
        rejects(study.verify,run,evaluation_pin,None,freeze_pin)

    def update(folder, record, name, value):
        (folder/name).write_bytes(study.canonical(value)+b"\n")
        record["outputs"][name] = study.sha(folder/name)

    def repin(folder, record):
        record.pop("manifest_sha256")
        pin = study.digest(record)
        (folder/"manifest.json").write_bytes(study.canonical(dict(record,manifest_sha256=pin)))
        return pin

    # Deliberately recompute every affected outer digest. These checks exercise
    # semantic validation independently of whether a trusted pin has survived.
    for case in ("missing_day","wrong_costs","wrong_targets","unbound_training","wrong_ranking"):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)/"fit"
            shutil.copytree(frozen,folder)
            record = study.load(folder/"manifest.json")
            if case=="missing_day":
                del record["attempts"][study.DEV[-1]]
            elif case=="wrong_costs":
                update(folder,record,"costs.json",dict.fromkeys("AFECXDU",301))
            else:
                lock = study.load(folder/"owners.json")
                if case=="wrong_targets":
                    lock["targets"] = []
                elif case=="wrong_ranking":
                    assert len(lock["top_100"])>1
                    lock["top_100"].reverse()
                else:
                    fit = lock["fits"]["2"]
                    fit["fit"]["training"][0]["receipt_sha256"] = "0"*64
                    fit["fit_sha256"] = study.digest(fit["fit"])
                lock.pop("lock_sha256")
                lock["lock_sha256"] = study.digest(lock)
                update(folder,record,"owners.json",lock)
            rejects(study.verify,folder,repin(folder,record))

    for case in ("latency","episodes","stratum","alias","wrong_width","one_worker","job_count",
                 "extra_attempt","missing_arm","duplicate_session","bool_schema","unlisted_file",
                 "wrong_clock","linked_arm","swapped_arms"):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)/"run"
            shutil.copytree(run,folder)
            record = study.load(folder/"manifest.json")
            data = study.load(folder/"paired.json")
            day = study.TEST[0]
            cell = data["2/300"]["days"][day]
            timings = cell["timings"]["hash"]["jobs"]
            if case=="latency":
                timings["latency_ns"]["p50"] += 1
            elif case=="episodes":
                timings["latency_ns"]["episodes"] = timings["wait_ns"]["episodes"]%timings["wait_ns"]["n"]+1
            elif case=="stratum":
                cell["strata"]["late"] = cell["strata"].pop("early")
            elif case=="alias":
                cell["blocks"]["1/-0570"] = cell["blocks"].pop("1/-570")
            elif case=="wrong_width":
                cell["blocks"]["5/0"] = cell["blocks"].pop("5/-114")
            elif case=="one_worker":
                for metric in data["1/300"]["days"][day]["timings"]["cpu"]["jobs"].values():
                    metric["p50"] += 1
            elif case=="job_count":
                for setting in data.values():
                    for arm in study.ARMS:
                        for metric in setting["days"][day]["timings"][arm]["jobs"].values():
                            metric["n"] += 1
                for arm in study.ARMS:
                    cell["universe"][arm]["full"]["jobs"] += 1
            elif case=="extra_attempt":
                record["attempts"]["omitted"] = dict(status="invalid",reason="omitted")
            elif case=="duplicate_session":
                record["attempts"][day]["semantic_sha256"] = record["attempts"][study.TEST[-1]]["semantic_sha256"]
            elif case=="bool_schema":
                record["schema"] = True
            elif case=="unlisted_file":
                update(folder,record,"extra.json",{})
            elif case=="wrong_clock":
                record["config"]["timing"] = "different model"
                record["config_sha256"] = study.digest(record["config"])
            else:
                name = day+"-2-300-hash.tsv"
                path = folder/name
                if case=="missing_arm":
                    del record["outputs"][name]
                    path.unlink()
                elif case=="linked_arm":
                    path.unlink()
                    path.symlink_to(run/name)
                else:
                    shutil.copyfile(folder/(day+"-2-300-cpu.tsv"),path)
                    record["outputs"][name] = study.sha(path)
            update(folder,record,"paired.json",data)
            rejects(study.verify,folder,repin(folder,record))


def exercise(base, exe):
    inv = dict(schema=1, scope="synthetic", sessions={})
    for i, day in enumerate(study.DEV+study.TEST):
        path = base/date.fromisoformat(day).strftime("S%m%d%y-v50.txt.gz")
        wire = scale_archive(fixture(True, 7+i), 300)
        path.write_bytes(gzip.compress(wire, mtime=0))
        inv["sessions"][day] = dict(provider="fixture", authorization="synthetic", file=path.name, source_id=day,
                                    sha256=study.sha(path), stream_sha256=hashlib.sha256(wire).hexdigest())
    inventory = base/"inventory.json"
    inventory.write_text(json.dumps(inv))
    cfg = study.config(exe, study.inventory(inventory))
    capacity_checks(base,exe,inv)
    inv["sessions"][study.TEST[0]]["stream_sha256"] = inv["sessions"][study.DEV[1]]["stream_sha256"]
    inventory.write_text(json.dumps(inv))
    rejects(study.inventory, inventory)
    # A mid-run change must prevent release, even if the original pins match.
    drift = base/"changed"
    drift.mkdir()
    failed = study.manifest(drift,dict(cfg,executable_sha256="0"*64),{},"freeze",exe=exe,valid=True)
    assert not failed["valid"] and failed["attempts"]["configuration"]["status"]=="infrastructure_failure"
    rejects(study.source_revision, drift, "nasdaq_v1")
    # The on-disk inventory is currently different from cfg. A caller with
    # the pinned file and cached configuration must reject that discrepancy.
    bound = inventory,study.sha(inventory)
    source_drift = base/"source-drift"
    source_drift.mkdir()
    failure = study.freeze(exe,base,source_drift,cfg,inventory_binding=bound)
    assert not failure["valid"] and "inventory changed" in failure["attempts"]["configuration"]["reason"]
    inventory.write_text(json.dumps(cfg["inventory"]))
    binding = inventory,study.sha(inventory)
    with patch.object(study,"sha",wraps=study.sha) as hashed:
        study.check_sources(base,cfg,study.DEV,binding)
        assert [arg.args[0].name for arg in hashed.call_args_list]==[
            cfg["inventory"]["sessions"][d]["file"] for d in study.DEV]
    path = base/cfg["inventory"]["sessions"][study.TEST[-1]]["file"]
    saved = path.read_bytes()
    path.write_bytes(b"changed")
    rejects(study.check_sources,base,cfg,study.TEST,binding)
    path.write_bytes(saved)
    frozen = base/"freeze"
    frozen.mkdir()
    with patch.object(receipt,"parse",wraps=receipt.parse) as parse:
        fit = study.freeze(exe, base, frozen, cfg)
        assert parse.call_count == len(list(frozen.glob("*.tsv"))) == 7
    assert fit["valid"], fit["attempts"]
    pin = fit["manifest_sha256"]
    rejects(study.verify, frozen, "0"*64)
    out = base/"out"
    out.mkdir()
    with patch.object(receipt,"parse",wraps=receipt.parse) as parse:
        record = study.evaluate(exe, base, out, cfg, frozen, pin)
        assert parse.call_count == len(list(out.glob("*.tsv"))) == 57
    assert record["valid"], record["attempts"]
    study.verify(out, record["manifest_sha256"])
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"pilot"))
    import manuscript
    args = (exe,frozen,out,pin,record["manifest_sha256"],base/"draft")
    paper_pin = manuscript.build(*args)
    assert manuscript.verify(*args,paper_pin) == paper_pin
    linked_review(frozen,out,pin,record["manifest_sha256"])
    shared_corruption(base,frozen,out)
    rows = study.load(out/"paired.json")
    assert len(rows) == 9 and rows["1/300"]["summary"]["equal_day_per_10000"] == 0
    assert rows["2/300"]["summary"]["fairness"] is None
    for day in rows["2/300"]["days"].values():
        u = day["universe"]
        for method in ("hash","cpu"):
            assert u[method]["targets"]["eligible"] == 1
            assert u[method]["full"]["recoverable"] == day["total"][method+"_p"]
    assert all(r["summary"]["exposure_weighted"]["eligible"] == 3 for r in rows.values())
    from figures import render
    render(rows, "synthetic", base/"tables")
    report_pin = reporting(base, rows, study.verify(out,record["manifest_sha256"]))
    # Replacing a receipt with a different, individually valid session after
    # validation must invalidate the containing run before it is published.
    swapped = base/"swapped"
    swapped.mkdir()
    target = swapped/"changed.tsv"
    target.write_bytes((frozen/(study.DEV[0]+".tsv")).read_bytes())
    checked = receipt.validate_receipt(target)
    assert checked["file_sha256"] == study.sha(target)
    target.write_bytes((frozen/(study.DEV[1]+".tsv")).read_bytes())
    receipt.validate_receipt(target)
    bad = study.manifest(swapped,cfg,{},"freeze",exe=exe,valid=True,
                         validated_files={target.name:checked["file_sha256"]})
    assert not bad["valid"] and "output changed" in bad["attempts"]["configuration"]["reason"]
    changed_lock = base/"lock-drift"
    changed_lock.mkdir()
    expected = {}
    study.bound_json(changed_lock/"owners.json", {"workers":2},expected)
    (changed_lock/"owners.json").write_text('{"workers":4}')
    bad = study.manifest(changed_lock,cfg,{},"freeze",exe=exe,valid=True,validated_files=expected)
    assert not bad["valid"] and "owners.json" in bad["attempts"]["configuration"]["reason"]
    (out/"paired.json").write_bytes(b"{}")
    rejects(study.load,out/"paired.json",record["outputs"]["paired.json"])
    rejects(study.verify, out, record["manifest_sha256"])
    return record["manifest_sha256"], (base/"tables"/"daily.csv").read_bytes(), report_pin


if __name__ == "__main__":
    stats()
    timing_checks()
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        assert exercise(Path(a), Path(sys.argv[1])) == exercise(Path(b), Path(sys.argv[1]))
