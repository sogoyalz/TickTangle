"""Mutation tests for the audited boundaries. All input is synthetic."""
import gzip
import hashlib
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from replay_fixture import fixture, frame
from check_placement_baselines import run
from receipt import validate_receipt
from sensitivity import daily_rate, select_settings, BUCKETS_NS
from market_baseline_lock import read_job_counts
from check_archive_timing import evaluate, TYPES


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(f"accepted invalid input to {fn.__name__}")


def truncated_add(exe):
    """F12. A complete gzip member can still end inside a length-prefixed message."""
    session = fixture()
    prefix, close = session.split(frame(b"S", 0, 7, b"M"))
    add = frame(b"A",1,6,struct.pack(">QcI8sI",6,b"B",10,b"AAPL    ",103))
    assert len(add[2:]) == 36 and close
    def replay(wire):
        return subprocess.run([exe,"1","2"],input=gzip.compress(wire),capture_output=True,timeout=20)
    bad = replay(prefix + add[:-1])
    detail = f"ITCH record 10 at uncompressed byte offset {len(prefix)} (type A)"
    assert bad.returncode and not bad.stdout and detail.encode() in bad.stderr
    assert b"incomplete ITCH frame" in bad.stderr
    # Appending the session end cannot repair the clipped frame or legitimize any prefix scores.
    suffix = replay(prefix + add[:-1] + frame(b"S", 0, 7, b"M") + close)
    assert suffix.returncode and not suffix.stdout
    fresh = replay(prefix + add + frame(b"S", 0, 7, b"M") + close)
    assert not fresh.returncode and b"score\t" in fresh.stdout


def boundaries(exe):
    truncated_add(exe)
    stock = b"AAPL    "
    marker = frame(b"S", 0, 7, b"M")
    def replay(record):
        wire = fixture().replace(marker, record + marker)
        return subprocess.run([exe, "1", "2"], input=gzip.compress(wire), capture_output=True, timeout=20)

    def cross(loc, name):
        return frame(b"Q", loc, 6, struct.pack(">Q8sIQc", 10, name, 100, 1, b"O"))
    assert b"\tauction\n" in replay(cross(1, stock)).stdout
    for center in (b"B", b"X"):
        for action in (b"H", b"T"):
            result = replay(frame(b"h", 1, 6, stock+center+action))
            assert not result.returncode and b"score\t" in result.stdout
    for bad in [cross(1, b"MSFT    "), cross(1, b"AAPL   \0"), cross(3, stock), cross(0, stock),
                frame(b"h", 3, 6, stock+b"XH"), frame(b"h", 1, 6, b"MSFT    BH"),
                *(frame(b"h", 1, 6, stock+code) for code in (b"?H", b"Q?", b"B?", b"X\0", b"\0T"))]:
        result = replay(bad)
        assert result.returncode and not result.stdout


def receipts(exe, work):
    archive, path = work/"fixture.gz", work/"receipt"
    pins = []
    for stamp in (0, 1):
        archive.write_bytes(gzip.compress(fixture(), mtime=stamp))
        path.write_bytes(run(exe, archive, cost=300).stdout)
        pins.append(validate_receipt(path))
    assert pins[0]["archive_sha256"] != pins[1]["archive_sha256"]
    assert pins[0]["semantic_sha256"] == pins[1]["semantic_sha256"]
    valid = path.read_bytes()
    assert pins[-1]["file_sha256"] == hashlib.sha256(valid).hexdigest()
    assert pins[-1]["job_counts"] == {"AAPL": 5}
    for corrupt in (b"", valid[:-1], valid+b"\n", valid+valid, valid[:12], valid.replace(b"receipt_sha256", b"changed_sha256")):
        path.write_bytes(corrupt)
        rejects(validate_receipt, path)
    body = valid.split(b"receipt_sha256")[0]
    for row in body.splitlines(keepends=True):
        for replacement in (b"", row+row, row.rsplit(b"\t", 1)[0]+b"\n"):
            changed = body.replace(row, replacement, 1)
            path.write_bytes(changed+b"receipt_sha256\t"+hashlib.sha256(changed).hexdigest().encode()+b"\n")
            rejects(read_job_counts, path)


def calibration():
    rows = [dict(first_ordinal=i, last_ordinal=i, jobs=1, active_median_ns=100,
                 **{k: int(k == kind) for k in TYPES}) for i, kind in enumerate(TYPES+"A", 1)]
    assert evaluate(rows, 7)["status"] == "within"
    for patch in (dict(A=2, jobs=2), dict(jobs=0), dict(first_ordinal=0), dict(last_ordinal=7),
                  dict(first_ordinal=7), dict(A=0), dict(active_median_ns=float("nan")),
                  dict(active_median_ns=float("inf")), dict(jobs=True)):
        rejects(evaluate, rows[:-1]+[{**rows[-1], **patch}], 7)
    rejects(evaluate, rows, 7, 9)
    rows[0].update(A=0, F=1)
    assert evaluate(rows, 7)["status"] == "unresolved"


def outputs(timing, archive, clock, pairs):
    data = gzip.compress(fixture(True, 7))
    for command, count in (([timing], 69), ([archive,"3","8","4","2"], 3), ([clock], 7), ([pairs], 45)):
        result = subprocess.run(command, input=data, capture_output=True, check=True, timeout=90)
        if count:
            assert len(result.stdout.splitlines()) == count
        # A read-only descriptor fails at write or final flush on both Linux and macOS.
        with open(os.devnull, "rb") as sink:
            result = subprocess.run(command, input=data, stdout=sink, stderr=subprocess.PIPE, timeout=90)
        assert result.returncode and b"could not write" in result.stderr, result.stderr


if __name__ == "__main__":
    boundaries(sys.argv[1])
    with tempfile.TemporaryDirectory() as folder:
        receipts(sys.argv[1], Path(folder))
    exposure = {"a": 10, "b": 1000}
    assert daily_rate(dict(a=1,b=0), exposure)*10000 == 500
    assert daily_rate(dict(a=0,b=2), exposure)*10000 == 10
    for n in (0, -1, True, 2.5):
        rejects(daily_rate, {"a": 0}, {"a": n})
    rejects(daily_rate, {"a": 0}, exposure)
    rejects(daily_rate, {"a": 11, "b": 0}, exposure)
    a, b = dict(a=1,b=0), dict(a=0,b=2)
    settings = [dict(bucket_ns=size, offset_ns=offset, recoverable_by_day={
        "cpu": a, "peak": b, "volume": b, "co_burst": b if size == 10000 else a})
        for size in BUCKETS_NS for offset in (0, size//2)]
    winner, _, method = select_settings(settings, exposure)
    assert winner["bucket_ns"] == 10000 and method == "volume"
    rejects(select_settings, settings[:-1], exposure)
    rejects(select_settings, settings+settings[:1], exposure)
    calibration()
    outputs(*sys.argv[2:])
