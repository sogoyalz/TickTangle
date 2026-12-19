"""Compare browser diagnostics against the native replay and Phase 7 analysis."""
import base64
from contextlib import ExitStack
from datetime import date
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from check_lab import HERE, TYPES, fit, write_receipt
from baselines import stable_owner
from receipt import validated
import paired


def same(actual, expected):
    for k in [*paired.zero(), "net"]:
        assert actual[k] == expected[k], (k, actual[k], expected[k])


def check(exe, folder):
    fixture = json.loads(subprocess.check_output(["node", HERE/"check_sensitivity.cjs", "--json"]))
    result = fixture["result"]
    cfg = result["lock"]["config"]
    assert cfg["targets"] == "AAPL MSFT NVDA TSLA AMZN INTC CSCO QQQ SPY IBM".split()
    training, archives = {}, {}
    assert len(cfg["sessions"]) == len(fixture["streams"]) == 5
    assert len(result["days"]) == 3
    for entry, encoded in zip(cfg["sessions"], fixture["streams"]):
        raw = base64.b64decode(encoded, validate=True)
        assert hashlib.sha256(raw).hexdigest() == entry["stream"]
        day = date.fromisoformat(entry["date"])
        path = folder/f"{day}.gz"
        path.write_bytes(gzip.compress(raw, mtime=0))
        archives[str(day)] = path
        if entry["role"] == "training":
            receipt = folder/f"{day}.tsv"
            with receipt.open("wb") as stream:
                write_receipt(exe, path, 300, 2, stream)
            training[day] = receipt
    maps = {}
    for workers in (1, 2, 4):
        fitted = fit(training, dict.fromkeys(TYPES, 300), workers, 1729, 100000, 34200000000004)
        maps[workers] = fitted["maps"]
        for m in paired.ARMS:
            assert dict(cfg["maps"][str(workers)][m]) == maps[workers][m]
        features = fitted["features"]
        assert cfg["top"] == sorted(features, key=lambda s: (-features[s]["work_ns"], s))[:100]

    for workers, cost in [(2, n) for n in (50, 100, 225, 300, 375, 600, 1000)]+[(1, 300), (4, 300)]:
        key = f"{workers}/{cost}"
        days = {}
        for day in result["days"]:
            label = day["date"]
            arms = {}
            with ExitStack() as stack:
                for m in paired.ARMS:
                    names = ("AAPL", "MSFT", "NEWX" if label == "2000-01-05" else "RIVL")
                    owners = {s: maps[workers][m].get(s, stable_owner(s, 1729, workers)) for s in names}
                    archive_sha256 = hashlib.sha256(archives[label].read_bytes()).hexdigest()
                    placement = json.dumps(dict(schema=1, workers=workers, owners=owners,
                                                archive_sha256=archive_sha256)).encode()
                    path = folder/f"{m}.tsv"
                    with path.open("wb") as stream:
                        write_receipt(exe, archives[label], cost, workers, stream, resolved_map=placement)
                    arms[m] = stack.enter_context(validated(path))
                current = days[label] = paired.pair(arms, market=True)
                same(day["totals"][key], current["total"])
                if key == "2/300":
                    for group in ("symbols", "strata", "blocks"):
                        actual = day["primary"][group]
                        assert actual.keys() == current[group].keys()
                        for k, row in actual.items():
                            same(row, current[group][k])
                    nested = paired.nested_workloads(arms, cfg["targets"], cfg["top"])
                    assert sorted(day["universe"]["absent"]) == nested["absent_targets"]
                    for level, row in day["universe"]["result"].items():
                        for m in paired.ARMS:
                            expected = nested[m][level]
                            for k in ("jobs", "eligible", "intrinsic"):
                                assert row[k] == expected[k]
                            assert row[m+"_p"] == expected["recoverable"]
        reference = paired.summarize(days, list(days), primary=False)
        scenario = result["summary"]["scenarios"][key]
        same(scenario["total"], reference["exposure_weighted"])
        assert math.isclose(scenario["equalDay"], reference["equal_day_per_10000"], abs_tol=1e-10)
        assert math.isclose(scenario["pooled"], reference["exposure_weighted"]["net_per_10000"], abs_tol=1e-10)
        if key == "2/300":
            for row in result["summary"]["symbols"]:
                same(row["total"], reference["symbols"][row["symbol"]])
            for row in result["summary"]["omissions"]:
                expected = reference["omit_one_block_range"][str(row["width"])]
                assert len(row["range"]) == len(expected) == 2
                assert all(math.isclose(a, b, abs_tol=1e-10) for a, b in zip(row["range"], expected))
        print(key, "matched on all three evaluation days", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]), Path(tmp))
