"""Freeze, evaluate and verify the reduced v1 study in separate fresh private directories."""
import argparse
import gzip
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from contextlib import ExitStack
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"python/placement"))
from lock_maps import canonical, digest, write_lock
from market_baseline_lock import (DEVELOPMENT_DATES, EVALUATION_DATES, PROTOCOL_SHA256, TARGETS,
                                  _fit_development, _resolve_phase7)
from receipt import require, validated, validate_receipt
from replay_receipt import write_receipt
from paired import ARMS, OPEN, CLOSE, pair, summarize, nested_workloads

SETTINGS = [(2, c) for c in (300, 225, 375, 50, 100, 600, 1000)] + [(1, 300), (4, 300)]
DEV = list(map(str, DEVELOPMENT_DATES))
TEST = list(map(str, EVALUATION_DATES))


def load(path, expected=None):
    def unique(items):
        require(len(items) == len(dict(items)), "duplicate manifest field")
        return dict(items)
    raw = path.read_bytes()
    require(expected is None or hashlib.sha256(raw).hexdigest() == expected, "file changed after verification")
    return json.loads(raw, object_pairs_hook=unique)


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def inventory(path):
    return check_inventory(load(path), DEV+TEST)


def check_inventory(obj, dates):
    require(isinstance(obj, dict) and set(obj) == {"schema", "scope", "sessions"} and type(obj["schema"]) is int and obj["schema"] == 1
            and obj["scope"] in ("synthetic", "nasdaq_v1") and isinstance(obj["sessions"], dict)
            and set(obj["sessions"]) == set(dates),
            "expected a complete v1 inventory")
    for day, entry in obj["sessions"].items():
        require(isinstance(entry, dict) and set(entry) == {"file", "provider", "authorization", "source_id", "sha256", "stream_sha256"}
                and all(isinstance(v, str) and v.strip() for v in entry.values()), "incomplete provenance")
        require(all(re.fullmatch("[a-f0-9]{64}", entry[k]) for k in ("sha256", "stream_sha256")), "bad pin")
        require(entry["file"] == date.fromisoformat(day).strftime("S%m%d%y-v50.txt.gz"), "wrong date/file")
    for key in ("sha256", "stream_sha256", "source_id"):
        require(len({s[key] for s in obj["sessions"].values()}) == len(dates), "duplicate session")
    return obj


def inspect_source(path, spec, market):
    require(sha(path) == spec["sha256"], "wrong compressed source")
    stream = hashlib.sha256()
    marks = []
    count = 0
    with gzip.open(path, "rb") as source:
        while prefix := source.read(2):
            size = int.from_bytes(prefix, "big")
            if prefix == b"\0\0":
                stream.update(prefix)
                require(not source.read(1), "bytes after the end marker")
                break
            require(len(prefix) == 2 and 11 <= size <= 50, "invalid frame")
            body = source.read(size)
            require(len(body) == size, "short frame")
            stream.update(prefix)
            stream.update(body)
            count += 1
            if body[:1] == b"S" and body[11:] in (b"Q", b"M"):
                marks.append([body[11:].decode(), int.from_bytes(body[5:11], "big")])
    require(stream.hexdigest() == spec["stream_sha256"], "wrong uncompressed stream")
    if market:
        require(marks == [["Q", OPEN], ["M", CLOSE]], "regular-hours markers need review")
    return dict(frames=count, markers=marks, bytes=path.stat().st_size)


def source_revision(root, scope):
    if (root/".git").exists():
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        return revision, "docs/analysis_protocol_v1.md"
    require(scope == "synthetic", "standalone copies support synthetic input only")
    if not (root/"SOURCE_MANIFEST.json").exists():
        marker = root / "ARCHIVE_REVISION"
        require(marker.is_file() and not marker.is_symlink(),
                "Unbound source tree. Use a Git checkout, git archive, or verified synthetic source pack.")
        revision = marker.read_text(encoding="ascii").strip()
        require(re.fullmatch("[0-9a-f]{40}", revision), "Unexpanded archive revision. Use a Git checkout or git archive.")
        return revision, "docs/analysis_protocol_v1.md"
    record = load(root/"SOURCE_MANIFEST.json")
    require(set(record)=={"schema","scope","base_commit","files"} and type(record["schema"]) is int
            and record["schema"]==1 and record["scope"]=="synthetic_source"
            and re.fullmatch("[0-9a-f]{40}",record["base_commit"]), "invalid source manifest")
    files = record["files"]
    require(isinstance(files,dict) and {"CMakeLists.txt","python/analysis/study.py","protocol_v1.txt"} <= files.keys(),
            "incomplete source manifest")
    compiled = {str(p.relative_to(root)) for folder in ("python","apps","include","src")
                for p in (root/folder).rglob("*") if p.suffix in (".py",".hpp",".cpp")}
    require(compiled <= files.keys(), "unlisted source file")
    for name, pin in files.items():
        path = root/name
        require(not Path(name).is_absolute() and ".." not in Path(name).parts and
                path.resolve()==path and path.is_file() and sha(path)==pin, "source mismatch")
    return record["base_commit"], "protocol_v1.txt"


def protocol_fields():
    return dict(schema=1, protocol_sha256=PROTOCOL_SHA256, training=DEV, evaluation=TEST,
                settings=SETTINGS, seed=1729, workload="all displayed AFECXDU, full session",
                universe="all directory symbols", timing="exchange ns, ordinal ties, fixed ns/job",
                arms=ARMS, eligibility="v1 price pair", overload_ns=[600,1000])


def config(exe, inv):
    revision, protocol = source_revision(ROOT, inv["scope"])
    require(sha(ROOT/protocol) == PROTOCOL_SHA256, "changed protocol")
    modules = {str(p.relative_to(ROOT)): sha(p) for folder in ("analysis", "placement")
               for p in (ROOT/"python"/folder).glob("*.py")}
    cpp = {str(p.relative_to(ROOT)): sha(p) for folder in ("include","src","apps")
           for p in (ROOT/folder).rglob("*") if p.suffix in (".cpp",".hpp")}
    return dict(**protocol_fields(), source_commit=revision, native_sources_sha256=digest(cpp),
                python_sources=modules, executable_sha256=sha(exe), inventory=inv,
                environment=[platform.platform(), platform.python_version()])


def receipt(exe, archive, path, cost=300, workers=2, mapping=None):
    with path.open("xb") as output:
        write_receipt(exe, archive, cost, workers, output, resolved_map=mapping)


def bound_json(path, value, validated_files):
    # Pin the intended bytes, rather than trusting whatever exists at finalization.
    validated_files[path.name] = hashlib.sha256(canonical(value)+b"\n").hexdigest()
    write_lock(path, value, private=True)


def check_sources(base, cfg, dates, inventory_binding):
    """Recheck only the phase actually consumed, including the CLI inventory file."""
    inv = cfg["inventory"]
    for day in dates:
        spec = inv["sessions"][day]
        path = base/spec["file"]
        require(not path.is_symlink() and path.is_file() and sha(path)==spec["sha256"],
                f"source changed before finalization: {day}")
    if inventory_binding is not None:
        path, pin = inventory_binding
        require(not path.is_symlink() and path.is_file() and digest(load(path,pin))==digest(inv),
                "inventory changed before finalization")


def manifest(root, cfg, attempts, kind, *, exe, validated_files=None, source_base=None,
             inventory_binding=None, **extra):
    files = {p.name: sha(p) for p in root.iterdir() if p.is_file()}
    try:
        if validated_files is not None:
            for name, pin in validated_files.items():
                require(files.get(name) == pin, f"validated output changed before finalization: {name}")
            if extra.get("valid"):
                require(files == validated_files and not root.is_symlink() and all(
                        p.is_file() and not p.is_symlink() and p.stat().st_nlink==1 for p in root.iterdir()),
                        "unexpected file in study output")
                if source_base is not None:
                    check_sources(source_base,cfg,DEV if kind=="freeze" else TEST,inventory_binding)
        require(digest(config(exe, cfg["inventory"])) == digest(cfg), "source or executable changed during run")
    except Exception as error:
        attempts["configuration"] = dict(status="infrastructure_failure", reason=str(error))
        extra["valid"] = False
    body = dict(schema=1, kind=kind, config=cfg, config_sha256=digest(cfg), outputs=files,
                attempts=attempts, **extra)
    record = dict(body, manifest_sha256=digest(body))
    write_lock(root/"manifest.json", record, private=True)
    return record


def _sha256(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def _complete_inventory(root, record):
    cfg, attempts = record["config"], record["attempts"]
    freeze = record["kind"] == "freeze"
    dates = DEV if freeze else TEST
    files = {f"{d}.tsv" for d in dates}
    expected = set(dates)
    if freeze:
        files.update(("development-smoke.json","costs.json","owners.json"))
        files.update(f"development-{arm}.tsv" for arm in ARMS)
    else:
        require(_sha256(record["freeze_pin"]), "invalid freeze pin")
        files.add("paired.json")
        for d in dates:
            for w,c in SETTINGS:
                expected.add(f"{d}/{w}/{c}")
                files.update(f"{d}-{w}-{c}-{arm}.tsv" for arm in ARMS)
    require(set(record["outputs"]) == files, "incomplete or unexpected study outputs")
    require(set(attempts) == expected, "extra or missing study attempts")
    require(all(attempts[k] == {"status":"valid"} for k in expected-set(dates)),
            "failed comparison in complete study")
    seen = set()
    for day in dates:
        row = attempts[day]
        require(set(row) == {"status","bytes","frames","receipt_bytes","markers","semantic_sha256",
                             "ledger_sha256","receipt_sha256"} and row["status"] == "valid"
                and all(type(row[k]) is int and row[k]>0 for k in ("bytes","frames","receipt_bytes"))
                and all(_sha256(row[k]) for k in ("receipt_sha256","ledger_sha256","semantic_sha256"))
                and row["receipt_bytes"]==(root/f"{day}.tsv").stat().st_size, "invalid session evidence")
        require(row["semantic_sha256"] not in seen, "repeated projected event stream")
        seen.add(row["semantic_sha256"])
        if cfg["inventory"]["scope"] == "nasdaq_v1":
            require(row["markers"] == [["Q",OPEN],["M",CLOSE]], "unverified market hours")


def _freeze_lock(root, record):
    """Check calendar and nested pins before touching any evaluation session."""
    from market_baseline_lock import WORKER_COUNTS
    costs = load(root/"costs.json",record["outputs"]["costs.json"])
    require(digest(costs)==digest(dict.fromkeys("AFECXDU",300)), "incorrect development costs")
    lock = load(root/"owners.json", record["outputs"]["owners.json"])
    expected = [dict(date=day,archive_sha256=record["config"]["inventory"]["sessions"][day]["sha256"],
                     receipt_sha256=record["attempts"][day]["receipt_sha256"],
                     semantic_sha256=record["attempts"][day]["semantic_sha256"]) for day in DEV]
    require(digest({k:v for k,v in lock.items() if k!="lock_sha256"})==lock["lock_sha256"]
            and lock["targets"]==list(TARGETS) and lock["evaluation_dates"]==TEST
            and lock["protocol_sha256"]==PROTOCOL_SHA256 and lock["primary_workers"]==2
            and set(lock["fits"])==set(map(str,WORKER_COUNTS)), "incorrect development lock")
    symbols = None
    for workers in WORKER_COUNTS:
        entry = lock["fits"][str(workers)]
        fit = entry["fit"]
        require(entry["fit_sha256"]==digest(fit) and fit["training"]==expected
                and digest(fit["costs_ns"])==digest(costs) and fit["seed"]==1729
                and type(fit["workers"]) is int and fit["workers"]==workers
                and set(fit["maps"])==set(ARMS), "unbound development fit")
        for arm in ARMS:
            mapping = fit["maps"][arm]
            if symbols is None:
                symbols = set(mapping)
            require(entry["owner_sha256"][arm]==digest(mapping) and set(mapping)==symbols
                    and all(type(w) is int and 0<=w<workers for w in mapping.values()),
                    "incorrect development assignment")
    require(len(set(lock["top_100"]))==len(lock["top_100"])==min(100,len(symbols))
            and set(lock["top_100"])<=symbols, "incorrect development ranking")
    return lock


def verify_files(root, pin):
    """Check a pinned inventory. Callers still need strict receipt reconciliation."""
    require(root.is_dir() and not root.is_symlink() and all(
        p.is_file() and not p.is_symlink() and p.stat().st_nlink==1 for p in root.iterdir()),
        "expected direct, unlinked study files")
    record = load(root/"manifest.json")
    body = {k:v for k,v in record.items() if k != "manifest_sha256"}
    require(set(record) == {"manifest_sha256","schema","kind","config","config_sha256","outputs","attempts","valid"}
            | ({"freeze_pin"} if record.get("kind") == "evaluation" else set())
            and record["kind"] in ("evaluation", "freeze") and type(record["valid"]) is bool
            and type(record["schema"]) is int and record["schema"]==1, "invalid manifest schema")
    cfg = record["config"]
    require(record["manifest_sha256"] == digest(body) == pin and digest(cfg) == record["config_sha256"],
            "manifest pin or configuration mismatch")
    require({p.name:sha(p) for p in root.iterdir() if p.name != "manifest.json"} == record["outputs"],
            "output inventory changed")
    check_inventory(cfg["inventory"], DEV+TEST)
    fixed = protocol_fields()
    require(set(cfg)==set(fixed) | {"source_commit","native_sources_sha256","python_sources",
                                   "executable_sha256","inventory","environment"}
            and digest({k:cfg[k] for k in fixed})==digest(fixed), "incorrect study design")
    require(re.fullmatch("[0-9a-f]{40}",cfg["source_commit"]) and _sha256(cfg["native_sources_sha256"])
            and _sha256(cfg["executable_sha256"]) and isinstance(cfg["environment"],list)
            and len(cfg["environment"])==2 and all(isinstance(v,str) and v for v in cfg["environment"])
            and isinstance(cfg["python_sources"],dict)
            and {"python/analysis/study.py","python/analysis/paired.py",
                 "python/placement/receipt.py"} <= cfg["python_sources"].keys()
            and all(_sha256(v) for v in cfg["python_sources"].values()), "invalid study provenance")
    if record["valid"]:
        _complete_inventory(root,record)
    return record


def verify(root, pin, frozen=None, freeze_pin=None):
    """Rebuild a complete study from receipts, without opening any archive."""
    from study_report import validate
    record = verify_files(root, pin)
    require(record["valid"], "complete pinned run required")
    cfg = record["config"]
    market = cfg["inventory"]["scope"]=="nasdaq_v1"
    freeze = record["kind"]=="freeze"
    files, sources, seen = {}, {}, set()
    lock = None
    if frozen is not None or freeze_pin is not None:
        require(not freeze and frozen is not None and freeze_pin==record["freeze_pin"],
                "matching development folder and pin required")
        previous = verify(frozen,freeze_pin)
        require(previous["kind"]=="freeze" and previous["config_sha256"]==record["config_sha256"],
                "incompatible development freeze")
        lock = _freeze_lock(frozen,previous)
        seen.update(r["semantic_sha256"] for r in previous["attempts"].values())
    for day in DEV if freeze else TEST:
        name = day+".tsv"
        meta = validate_receipt(root/name)
        stats = record["attempts"][day]
        require(meta["schema"]==5 and meta["workers"]==2 and meta["cost_ns"]==300
                and meta["archive_sha256"]==cfg["inventory"]["sessions"][day]["sha256"]
                and meta["messages"]==stats["frames"] and all(meta[k]==stats[k] for k in
                ("receipt_sha256","semantic_sha256","ledger_sha256")), "incorrect reference receipt")
        require(meta["semantic_sha256"] not in seen,"repeated projected event stream")
        seen.add(meta["semantic_sha256"])
        sources[date.fromisoformat(day)] = meta
        files[name] = meta["file_sha256"]
    if freeze:
        lock = _freeze_lock(root,record)
        require(digest(_fit_development(sources))==digest(lock), "development assignments differ")
        smoke = development_join(root,lock,sources[max(sources)],market,files)
        require(digest(smoke)==digest(load(root/"development-smoke.json",
                record["outputs"]["development-smoke.json"])), "development join differs")
    else:
        report = load(root/"paired.json", record["outputs"]["paired.json"])
        validate(report,record,TEST,SETTINGS)
        owners = {}
        for day in TEST:
            ref = sources[date.fromisoformat(day)]
            for w,c in SETTINGS:
                value = reconcile_pair(root,lock,day,files,w,c,ref,market,owner_checks=owners)
                stored = report[f"{w}/{c}"]["days"][day]
                if lock is None and (w,c)==(2,300):
                    # The top-100 ranking is only available with the development freeze.
                    for cell in (value,stored):
                        for arm in ARMS:
                            del cell["universe"][arm]["training_top_plus_targets"]
                require(digest(value)==digest(stored), f"unreconciled paired cell {day}/{w}/{c}")
    require(files=={k:v for k,v in record["outputs"].items() if k.endswith(".tsv")},
            "receipt changed during verification")
    return record


def failure(error):
    return dict(status="infrastructure_failure" if isinstance(error, OSError) else "invalid",
                reason=f"{type(error).__name__}: {error}")


def directory(exe, base, root, cfg, day, validated_files):
    spec = cfg["inventory"]["sessions"][day]
    archive = base/spec["file"]
    require(not archive.is_symlink(), "expected direct session archive")
    stats = inspect_source(archive, spec, cfg["inventory"]["scope"] == "nasdaq_v1")
    path = root/f"{day}.tsv"
    receipt(exe, archive, path)
    meta = validate_receipt(path)
    require(meta["schema"] == 5 and meta["workers"] == 2 and meta["cost_ns"] == 300,
            "invalid reference receipt configuration")
    require(meta["archive_sha256"] == spec["sha256"] and meta["messages"] == stats["frames"],
            "source identity or frame inventory changed")
    validated_files[path.name] = meta["file_sha256"]
    stats.update(status="valid", semantic_sha256=meta["semantic_sha256"], ledger_sha256=meta["ledger_sha256"],
                 receipt_sha256=meta["receipt_sha256"],
                 receipt_bytes=path.stat().st_size)
    return meta, stats


def development_join(root, lock, ref, market, validated_files, generate=None):
    day = DEV[-1]
    owners = lock["fits"]["2"]["fit"]["maps"]
    with ExitStack() as stack:
        arms = {}
        for method in ARMS:
            mapping = {s: owners[method][s] for s in ref["symbols"].values()}
            encoded = canonical(dict(schema=1, workers=2, owners=mapping, archive_sha256=ref["archive_sha256"],
                                     scope="development_smoke", date=day, method=method))
            out = root/f"development-{method}.tsv"
            if generate is not None:
                generate(out, encoded)
            meta, db = stack.enter_context(validated(out))
            validated_files[out.name] = meta["file_sha256"]
            require(meta["archive_sha256"] == ref["archive_sha256"] and
                    meta["workers"] == 2 and meta["cost_ns"] == 300 and
                    meta["owners"] == mapping and meta["owner_map_sha256"] == hashlib.sha256(encoded).hexdigest()
                    and meta["population_sha256"] == ref["population_sha256"], "development map disagreement")
            arms[method] = meta, db
        smoke = pair(arms, market=market)
        require(smoke["status"] == "valid", "development join has no exposure")
        return smoke


def freeze(exe, base, root, cfg, *, inventory_binding=None):
    directories, attempts, validated_files = {}, {}, {}
    for day in DEV:
        try:
            directories[date.fromisoformat(day)], attempts[day] = directory(exe, base, root, cfg, day, validated_files)
        except Exception as error:
            attempts[day] = failure(error)
    try:
        lock = _fit_development(directories)
        # In-sample development smoke check, explicitly separate from held-out resolution.
        source = base/cfg["inventory"]["sessions"][DEV[-1]]["file"]
        smoke = development_join(root, lock, directories[DEVELOPMENT_DATES[-1]],
                                 cfg["inventory"]["scope"] == "nasdaq_v1", validated_files,
                                 lambda out, encoded: receipt(exe, source, out, mapping=encoded))
        bound_json(root/"development-smoke.json", smoke, validated_files)
        bound_json(root/"owners.json", lock, validated_files)
        bound_json(root/"costs.json", dict.fromkeys("AFECXDU", 300), validated_files)
    except Exception as error:
        attempts["fit"] = failure(error)
    return manifest(root, cfg, attempts, "freeze", exe=exe, validated_files=validated_files,
                    source_base=base, inventory_binding=inventory_binding, valid="fit" not in attempts)


def comparison(exe, archive, root, lock, day, validated_files, workers, cost, reference, market):
    return reconcile_pair(root, lock, day, validated_files, workers, cost, reference, market,
                          lambda out, encoded: receipt(exe, archive, out, cost, workers, encoded))


def reconcile_pair(root, lock, day, validated_files, workers, cost, reference, market, generate=None, *, owner_checks=None):
    """Join the two arms to the unmodified day ledger, including across cost settings."""
    arms = {}
    with ExitStack() as stack:
        for method in ARMS:
            if lock is not None:
                resolved = _resolve_phase7(lock, lock["lock_sha256"], method, workers, lambda: reference, date.fromisoformat(day))
                if cost != 300:
                    # Keep assignments identical while naming the changed assumption explicitly.
                    resolved.pop("resolved_sha256")
                    resolved["cost_ns"] = cost
                    resolved["resolved_sha256"] = digest(resolved)
                encoded = canonical(resolved)+b"\n"
            else:
                require(generate is None and owner_checks is not None, "frozen assignments required to generate")
            out = root/f"{day}-{workers}-{cost}-{method}.tsv"
            if generate is not None:
                generate(out, encoded)
            meta, db = stack.enter_context(validated(out))
            validated_files[out.name] = meta["file_sha256"]
            require(meta["ledger_sha256"] == reference["ledger_sha256"],
                    "arm differs from original session ledger")
            if lock is not None:
                require(meta["owners"]==resolved["owners"] and
                        meta["owner_map_sha256"]==hashlib.sha256(encoded).hexdigest(), "invalid arm binding")
            if owner_checks is not None:
                key = day,workers,method
                require(owner_checks.setdefault(key,meta["owners"])==meta["owners"], "owners changed across costs")
            require(meta["archive_sha256"] == reference["archive_sha256"]
                    and meta["workers"] == workers and meta["cost_ns"] == cost
                    and meta["semantic_sha256"] == reference["semantic_sha256"], "invalid arm binding")
            arms[method] = meta, db
        report = pair(arms, market=market)
        if (workers, cost) == (2, 300):
            report["universe"] = nested_workloads(arms, TARGETS, set(lock["top_100"]) if lock else set())
        return report


def evaluate(exe, base, root, cfg, frozen, pin, *, inventory_binding=None):
    previous = verify_files(frozen, pin)
    require(previous["kind"] == "freeze" and previous["valid"] and previous["config_sha256"] == digest(cfg),
            "incompatible or incomplete development freeze")
    lock = _freeze_lock(frozen, previous)
    seen = {r["semantic_sha256"] for r in previous["attempts"].values()}
    attempts, validated_files = {}, {}
    tables = {f"{w}/{c}": {} for w,c in SETTINGS}
    for day in TEST:
        try:
            reference, attempts[day] = directory(exe, base, root, cfg, day, validated_files)
            require(reference["semantic_sha256"] not in seen, "repeated projected event stream")
            seen.add(reference["semantic_sha256"])
        except Exception as error:
            attempts[day] = failure(error)
            for days in tables.values():
                days[day] = attempts[day]
            continue
        for w, c in SETTINGS:
            key = f"{w}/{c}"
            try:
                archive = base/cfg["inventory"]["sessions"][day]["file"]
                row = comparison(exe, archive, root, lock, day, validated_files, w, c, reference,
                                 cfg["inventory"]["scope"] == "nasdaq_v1")
            except Exception as error:
                row = failure(error)
            tables[key][day] = row
            attempts[day+"/"+key] = {k:v for k,v in row.items() if k in ("status","reason")}
    report = {k:dict(days=days, summary=summarize(days, TEST, primary=k=="2/300")) for k,days in tables.items()}
    bound_json(root/"paired.json", report, validated_files)
    return manifest(root, cfg, attempts, "evaluation", exe=exe, freeze_pin=pin,
                    source_base=base, inventory_binding=inventory_binding,
                    validated_files=validated_files, valid=all(r["summary"] is not None for r in report.values()))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "evaluate", "verify", "render", "diagnose"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--frozen", type=Path)
    parser.add_argument("--pin")
    parser.add_argument("--development", type=Path, help="development folder for linked rendering")
    parser.add_argument("--freeze-pin", help="independent development pin for linked verification or rendering")
    args = parser.parse_args()
    if args.development is not None and args.command != "render":
        parser.error("--development is only for render")
    if args.freeze_pin is not None and args.command not in ("verify","render"):
        parser.error("--freeze-pin requires verify or render")
    if args.command == "verify":
        record = verify(args.output, args.pin, args.frozen, args.freeze_pin)
        if record["kind"]=="evaluation" and args.frozen is None:
            print("Evaluation receipts verified. Training assignments and top-100 membership require "
                  "--frozen and --freeze-pin.",file=sys.stderr)
        return
    if args.command in ("render", "diagnose"):
        from study_report import export
        record = (verify_files(args.frozen, args.pin) if args.command=="diagnose" else
                  verify(args.frozen, args.pin, args.development, args.freeze_pin))
        require(record["kind"] == "evaluation", "evaluation required")
        if args.command=="render" and args.development is None:
            print("Training assignments and top-100 membership were not rechecked. "
                  "Supply --development and --freeze-pin for a linked review.",file=sys.stderr)
        report = load(args.frozen/"paired.json", record["outputs"]["paired.json"])
        export(args.output, report, record, TEST, SETTINGS,
               diagnostic=args.command == "diagnose")
        return
    require(not args.inventory.is_symlink() and args.inventory.is_file(), "expected direct inventory")
    binding = args.inventory, sha(args.inventory)
    inv = check_inventory(load(*binding),DEV+TEST)
    cfg = config(args.executable, inv)
    if args.command == "evaluate":
        require(args.frozen is not None and args.pin is not None, "pinned development run required")
        require(verify(args.frozen,args.pin)["kind"]=="freeze", "development freeze required")
    args.output.mkdir(mode=0o700)
    params = args.executable, args.inventory.parent, args.output, cfg
    result = (freeze(*params, inventory_binding=binding) if args.command == "freeze" else
              evaluate(*params, args.frozen, args.pin, inventory_binding=binding))
    print(result["manifest_sha256"])
    if not result["valid"]:
        parser.exit(1, "incomplete run retained\n")


if __name__ == "__main__":
    main()
