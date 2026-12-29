"""Bind a development archive timing fit to independently reconstructed source blocks."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"python/analysis"))
import archive_calibration as calibration
import study
from receipt import require

LENGTHS = dict(A=36, F=40, E=31, C=36, X=23, D=19, U=35)
FIELDS = ("first_ordinal", "last_ordinal", "jobs", "symbols", "initialized_orders", "samples",
          "active_min_ns", "active_median_ns", "active_max_ns", "empty_median_ns", *calibration.TYPES)


def write(path, obj):
    raw = (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False)+"\n").encode()
    with path.open("xb") as dst:
        dst.write(raw)
    require(path.read_bytes() == raw, "incomplete calibration record")
    return hashlib.sha256(raw).hexdigest()


def change(book, kind, body):
    """Track remaining quantity only. The benchmark independently checks complete books."""
    require(len(body) == LENGTHS[kind], "wrong displayed message length")
    key = body[11:19]
    if kind in "AF":
        qty = int.from_bytes(body[20:24], "big")
    else:
        require(key in book, "unknown live order")
        old = book.pop(key)
        if kind == "D":
            return
        if kind == "U":
            key = body[19:27]
            qty = int.from_bytes(body[27:31], "big")
        else:
            reduction = int.from_bytes(body[19:23], "big")
            require(0 < reduction <= old, "invalid reduction")
            qty = old-reduction
            if not qty:
                return
    require(qty > 0 and key not in book, "invalid or duplicate order")
    book[key] = qty


def reconstruct(path, source, market, *, begin, end, max_jobs, block_jobs, max_live):
    require(all(type(v) is int and 0 <= v < 2**64 for v in (begin,end,max_jobs,block_jobs,max_live))
            and begin < end <= 86400*10**9 and 0 < block_jobs <= max_jobs and max_live > 0,
            "invalid archive window or limits")
    require(path.name == source["file"] and path.is_file() and not path.is_symlink()
            and study.sha(path) == source["sha256"], "wrong compressed archive")
    books, blocks, markers = {}, [], []
    stream = hashlib.sha256()
    previous = ordinal = live = peak = total = 0
    touched = set()
    mix = Counter()
    with gzip.open(path, "rb") as archive:
        while prefix := archive.read(2):
            length = int.from_bytes(prefix, "big")
            if prefix == b"\0\0":
                stream.update(prefix)
                require(not archive.read(1), "bytes after the end marker")
                break
            require(len(prefix) == 2 and 11 <= length <= 50, "invalid message size")
            body = archive.read(length)
            require(len(body) == length, "truncated message")
            ordinal += 1
            stream.update(prefix)
            stream.update(body)
            kind = chr(body[0])
            loc = int.from_bytes(body[1:3], "big")
            arrival = int.from_bytes(body[5:11], "big")
            require(previous <= arrival < 86400*10**9, "invalid archive clock")
            previous = arrival
            if kind == "S" and body[11:] in (b"Q", b"M"):
                markers.append((chr(body[11]), arrival))
            if arrival >= end or kind not in LENGTHS:
                continue
            book = books.setdefault(loc, {})
            if arrival >= begin:
                require(total < max_jobs, "measured job limit exceeded")
                if total % block_jobs == 0:
                    first = ordinal
                    touched.clear()
                    mix.clear()
                    initialized = 0
                if loc not in touched:
                    initialized += len(book)
                    touched.add(loc)
                mix[kind] += 1
                total += 1
                last = ordinal
                if total % block_jobs == 0:
                    blocks.append(block(first, last, touched, initialized, mix))
            before = len(book)
            change(book, kind, body)
            live += len(book)-before
            require(live <= max_live, "live order limit exceeded")
            peak = max(peak, live)
    if total % block_jobs:
        blocks.append(block(first, last, touched, initialized, mix))
    require(stream.hexdigest() == source["stream_sha256"], "uncompressed archive changed")
    if market:
        require(markers == [("Q", study.OPEN), ("M", study.CLOSE)], "session markers differ")
    require(total > 0, "no measured jobs")
    return dict(frames=ordinal, peak_live_orders=peak, jobs=total, blocks=blocks)


def block(first, last, touched, initialized, mix):
    return dict(first_ordinal=first, last_ordinal=last, jobs=sum(mix.values()),
                symbols=len(touched), initialized_orders=initialized, samples=9,
                **{k:mix[k] for k in calibration.TYPES})


def fit(raw, expected, training):
    require(raw.endswith(b"\n"), "unfinished timing output")
    rows = csv.reader(io.StringIO(raw.decode("ascii"), newline=""), strict=True)
    require(tuple(next(rows, ())) == FIELDS, "wrong timing columns")
    data = []
    for i, values in enumerate(rows):
        require(i < len(expected) and len(values) == len(FIELDS), "unexpected timing record")
        row = dict(zip(FIELDS, values))
        for key, value in expected[i].items():
            require(row[key] == str(value), f"block {i+1} differs from source in {key}")
        data.append(row)
    require(len(data) == len(expected), "missing timing block")
    return calibration.evaluate(data, training, len(expected))


def analysis_code():
    return {p.name:study.sha(p) for p in (Path(__file__), Path(calibration.__file__),
                                         Path(study.__file__), Path(sys.modules["receipt"].__file__))}


def run(folder, inventory, pin, day, executable, training, **window):
    folder.mkdir(mode=0o700)
    stage = "inventory"
    try:
        require(day in study.DEV, "development date required")
        record = study.load(inventory, pin)
        dates = [day] if set(record["sessions"]) == {day} else study.DEV + study.TEST
        study.check_inventory(record, dates)
        revision, protocol = study.source_revision(ROOT, record["scope"])
        require(study.sha(ROOT/protocol) == study.PROTOCOL_SHA256, "changed protocol")
        source = record["sessions"][day]
        path = inventory.parent/source["file"]
        stage = "preflight"
        require(type(training) is int and training >= 7, "need at least seven fitting blocks")
        plan = dict(schema=1, purpose="development_archive_timing", day=day, scope=record["scope"],
                    base_commit=revision, protocol_sha256=study.PROTOCOL_SHA256,
                    inventory_sha256=pin, source=source, window=window, training=training,
                    executable_sha256=study.sha(executable), analysis=analysis_code(),
                    environment=[platform.platform(), platform.python_version(), calibration.np.__version__])
        plan_pin = write(folder/"plan.json", plan)
        print("plan", plan_pin, flush=True)
        stage = "source"
        expected = reconstruct(path, source, record["scope"] == "nasdaq_v1", **window)
        source_pin = write(folder/"blocks.json", expected)
        require(len(expected["blocks"]) > training, "need a later holdout block")
        stage = "measurement"
        command = [executable.resolve(), *(str(window[k]) for k in ("begin","end","max_jobs","block_jobs"))]
        with path.open("rb") as archive, (folder/"timing.csv").open("xb") as out, (folder/"stderr").open("xb") as err:
            result = subprocess.run(command, stdin=archive, stdout=out, stderr=err)
        write(folder/"process.json", dict(exit=result.returncode))
        require(result.returncode == 0, f"native timing failed with exit {result.returncode}")
        stage = "validation"
        raw = (folder/"timing.csv").read_bytes()
        report = fit(raw, expected["blocks"], training)
        require(study.sha(path) == source["sha256"] and study.sha(inventory) == pin
                and study.sha(executable) == plan["executable_sha256"] and plan["analysis"] == analysis_code(),
                "source or executable changed")
        hashes = {"plan.json":plan_pin, "blocks.json":source_pin,
                  "timing.csv":hashlib.sha256(raw).hexdigest(),
                  "stderr":study.sha(folder/"stderr"), "process.json":study.sha(folder/"process.json")}
        require(all(study.sha(folder/k) == v for k,v in hashes.items()), "attempt changed")
        return write(folder/"report.json", dict(schema=1, files=hashes, fit=report,
                                                market_cost_approved=False))
    except Exception as exc:
        write(folder/"failure.json", dict(stage=stage, error=type(exc).__name__, reason=str(exc)))
        raise


def verify(folder, pin):
    names = {"plan.json","blocks.json","timing.csv","process.json","stderr"}
    require({p.name for p in folder.iterdir()} == names | {"report.json"} and all(
        p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1 for p in folder.iterdir()),
        "missing or unexpected attempt file")
    record = study.load(folder/"report.json", pin)
    require(record["files"] == {name:study.sha(folder/name) for name in names}
            and record["market_cost_approved"] is False and record["schema"] == 1, "changed attempt")
    plan = study.load(folder/"plan.json", record["files"]["plan.json"])
    expected = study.load(folder/"blocks.json", record["files"]["blocks.json"])
    require(plan["analysis"] == analysis_code() and plan["day"] in study.DEV
            and plan["protocol_sha256"] == study.PROTOCOL_SHA256
            and plan["purpose"] == "development_archive_timing"
            and study.load(folder/"process.json",record["files"]["process.json"]) == {"exit":0},
            "incompatible trial")
    study.check_inventory(dict(schema=1, scope=plan["scope"], sessions={plan["day"]:plan["source"]}),
                          [plan["day"]])
    window = plan["window"]
    jobs = expected["jobs"]
    size = window["block_jobs"]
    require(0 < jobs <= window["max_jobs"] and 0 < size <= window["max_jobs"]
            and 0 < expected["peak_live_orders"] <= window["max_live"]
            and len(expected["blocks"]) == (jobs+size-1)//size, "invalid source totals")
    for index, row in enumerate(expected["blocks"]):
        require(set(row) == set(FIELDS[:6]) | set(calibration.TYPES)
                and row["jobs"] == min(size, jobs-index*size)
                and row["last_ordinal"] <= expected["frames"]
                and row["initialized_orders"] <= expected["peak_live_orders"],
                "invalid source inventory")
    raw = (folder/"timing.csv").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == record["files"]["timing.csv"], "changed timing stream")
    result = fit(raw, expected["blocks"], plan["training"])
    require(study.canonical(result) == study.canonical(record["fit"]), "different fitted result")
    return result


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    launch = sub.add_parser("run")
    launch.add_argument("--inventory", type=Path, required=True)
    launch.add_argument("--day", required=True, choices=study.DEV)
    launch.add_argument("--executable", type=Path, required=True)
    for arg in ("begin","end","max-jobs","block-jobs","max-live","training"):
        launch.add_argument("--"+arg, type=int, required=True)
    for p in (launch, sub.add_parser("verify")):
        p.add_argument("folder", type=Path)
        p.add_argument("--pin", required=True)
    args = vars(parser.parse_args())
    if args.pop("action") == "run":
        print("report", run(**args))
    else:
        print(verify(**args)["status"])


if __name__ == "__main__":
    main()
