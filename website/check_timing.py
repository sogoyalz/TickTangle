"""Cross-check every generated timing value and witness against mapped native receipts."""
from contextlib import ExitStack
from datetime import date
from pathlib import Path
import base64
import gzip
import hashlib
import json
import os
import subprocess
import sys
import tempfile

from check_lab import HERE, TYPES, fit, write_receipt
from receipt import validated
import paired


def compare(actual, reference, db, population):
    table = "job j"
    if population == "barriers":
        table += " join version v using(id) where v.successor is not null"
    for metric, expr in (("latency_ns", "j.f-j.t"), ("wait_ns", "j.s-j.t"), ("delay_ns", "j.f-j.own")):
        values = db.execute(f"select {expr},j.id from {table} order by 1,2").fetchall()
        assert actual["n"] == len(values)
        assert actual["groups"] == reference["wait_ns"]["episodes"]
        for name, q in zip(("p50", "p95", "p99", "p99.9", "p99.99"), (5000, 9500, 9900, 9990, 9999)):
            item = actual[metric][name]
            rank = (q*len(values)+9999)//10000
            assert item["rank"] == rank
            expected = values[rank-1] if q == 5000 or (len(values)-rank >= 100 and actual["groups"] >= 2) else (None, None)
            assert (item["value"], item["ordinal"]) == expected, (population, metric, name, item, expected)
            if metric != "delay_ns":
                assert item["value"] == reference[metric][name]


def check(exe, folder):
    sample = json.loads(subprocess.check_output(["node", HERE/"check_timing.cjs", "--json"]))
    config = sample["plan"]["plan"]
    streams = sample["streams"]
    assert len(streams) == len(config["calendar"]) == 5
    archives, training = {}, {}
    for session, encoded in zip(config["calendar"], streams):
        raw = base64.b64decode(encoded, validate=True)
        assert hashlib.sha256(raw).hexdigest() == session["stream"]
        day = session["date"]
        path = archives[day] = folder/f"{day}.gz"
        path.write_bytes(gzip.compress(raw, mtime=0))
        if session["role"] == "training":
            receipt = folder/f"{day}.tsv"
            with receipt.open("wb") as out:
                write_receipt(exe, path, 300, 2, out)
            training[date.fromisoformat(day)] = receipt
    fitted = fit(training, dict.fromkeys(TYPES, 300), 2, 1729, 100000, 34200000000004)
    assert len(sample["result"]["days"]) == 3
    for day in sample["result"]["days"]:
        path = archives[day["date"]]
        arms = {}
        with ExitStack() as stack:
            for arm in paired.ARMS:
                owners = fitted["maps"][arm]
                assert owners == dict(config["lock"]["config"]["maps"][arm])
                placement = json.dumps(dict(schema=1, owners=owners, workers=2,
                                            archive_sha256=hashlib.sha256(path.read_bytes()).hexdigest())).encode()
                receipt = folder/f"{arm}.tsv"
                with receipt.open("wb") as out:
                    write_receipt(exe, path, 300, 2, out, resolved_map=placement)
                arms[arm] = stack.enter_context(validated(receipt))
            result = paired.pair(arms, market=True)
            for role, arm in (("candidate", "cpu"), ("reference", "hash")):
                for pop in ("jobs", "barriers"):
                    compare(day[role][pop], result["timings"][arm][pop], arms[arm][1], pop)
            print(day["date"], "both arms matched on job and barrier ranks, counts, groups and ordinals", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]), Path(tmp))
