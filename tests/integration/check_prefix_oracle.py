"""Differential checks on raw framed bytes and private, pinned local sources."""
from collections import Counter
from contextlib import redirect_stdout, redirect_stderr
import gzip
import hashlib
import io
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from unittest.mock import patch

from check_archive_oracle import history, invalid_cases
from replay_fixture import frame

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"pilot"))
import prefix_oracle as oracle


def sha(data):
    return hashlib.sha256(data).hexdigest()


def reject(function, reason):
    try:
        function()
    except ValueError as error:
        assert reason in str(error), error
    else:
        raise AssertionError(f"accepted {reason}")


def differential(exe, seeds):
    totals = Counter()
    for seed in range(seeds):
        session, t = history(seed)
        frames = session.frames[:len(session.frames) - seed % 5]
        wire = b"".join(frames)
        result = subprocess.run([exe, "--prefix"], input=wire, capture_output=True, check=True)
        outcome = oracle.compare(wire, len(frames), io.BytesIO(result.stdout))
        expected = Counter(chr(f[2]) for f in frames)
        assert outcome["counts"] == expected
        assert outcome["mutations"] == sum(expected[k] for k in "AFECXDU")
        assert outcome["trace_sha256"] == sha(result.stdout)
        for loc in (1, 3, 4):
            rows = [line for line in result.stdout.splitlines(keepends=True)
                    if not line.startswith(b"end ") and int(line.split()[1]) == loc]
            assert outcome["transitions"][str(loc)] == dict(updates=len(rows), sha256=sha(b"".join(rows)))
        assert outcome["instruments"] == outcome["registered"] == 3
        totals.update(expected)
    print("seeds", seeds, "frames", sum(totals.values()), "mutations", sum(totals[k] for k in "AFECXDU"))
    return totals


def corruption(exe):
    session, t = history(7)
    frames = session.frames[:-2]
    wire = b"".join(frames)
    def native(data):
        return subprocess.run([exe, "--prefix"], input=data, capture_output=True)
    # Long administrative preambles must still permit a first update at the cap.
    tick = int.from_bytes(frames[3][7:13], "big")
    filler = frame(b"B", 1, tick, bytes(8))
    limit = oracle.MAX_FRAMES
    assert limit >= 310_000
    boundary = b"".join(frames[:3]) + filler * (limit - 4) + frames[3]
    assert oracle.read_frames(io.BytesIO(boundary), limit) == boundary
    at_limit = native(boundary)
    assert at_limit.returncode == 0
    assert oracle.compare(boundary, limit, io.BytesIO(at_limit.stdout))["mutations"] == 1
    assert native(boundary + filler).returncode != 0
    trace = native(wire).stdout
    def compare(stream):
        return oracle.compare(wire, len(frames), io.BytesIO(stream))
    reject(lambda: compare(trace.replace(b"ALFA    ", b"ALFA   X", 1)), "frame 4")
    # Order 8 is below the best bid at its arrival. Change the order and then the level alone.
    lines = trace.splitlines(keepends=True)
    line = next(row for row in lines if b":B:95:20 " in row)
    for needle in (b":B:95:20 ", b" 95:20 "):
        assert needle in line
        changed = line.replace(needle, needle.replace(b"20", b"21"), 1)
        reject(lambda: compare(trace.replace(line, changed, 1)), "frame "+line.split()[0].decode())
    for altered in (trace+lines[0], trace[:-1], b"".join(lines[:-1])):
        reject(lambda: compare(altered), "final trace counts")
    for altered in (lines[0]+trace, trace[len(lines[0]):], lines[1]+lines[0]+b"".join(lines[2:])):
        reject(lambda: compare(altered), "trace mismatch")
    for name, bad, _ in invalid_cases(session, t):
        reject(lambda: oracle.compare(wire+bad, len(frames)+1, io.BytesIO(trace)),
               f"reference rejected frame {len(frames)+1}")
    for bad in (wire[:-1], b"".join(frames[1:]), b"".join(frames[:3]), wire+frames[1],
                b"".join(session.frames)+frames[0], wire+frame(b"D", 9, t, bytes(8))):
        assert native(bad).returncode != 0
    with Path(__file__).open("rb") as sink:
        for args, data in (([], frames[3]), (["--prefix"], wire)):
            result = subprocess.run([exe, *args], input=data, stdout=sink, stderr=subprocess.PIPE)
            assert result.returncode == 3 and b"could not write" in result.stderr
    with patch.object(oracle, "MAX_ENTRIES", 1):
        reject(lambda: compare(trace), "budget")
    for count in (False, 0, -1, oracle.MAX_FRAMES+1):
        reject(lambda: oracle.read_frames(io.BytesIO(wire), count), "count")
    reject(lambda: oracle.read_frames(io.BytesIO(wire[:-1]), len(frames)), "short")
    print("malformed frames, depth and order corruption, incomplete traces and output failures rejected")


def exercise(exe, folder):
    session, _ = history(3)
    # Incompressible administrative payloads ensure the saved range ends inside the gzip member.
    rng = random.Random(17)
    frames = session.frames[:-2]
    extra = [frame(b"B", 1, 90000+i, rng.getrandbits(64).to_bytes(8, "big")) for i in range(1200)]
    raw = b"".join(frames+extra+[frame(b"S", 0, 92000, b"M"), frame(b"S", 0, 92001, b"C")])
    data = gzip.compress(raw, mtime=0)
    day = oracle.study.DEV[0]
    archive = folder/"S120825-v50.txt.gz"
    archive.write_bytes(data)
    def record(name, obj):
        path = folder/name
        path.write_text(json.dumps(obj))
        return path, sha(path.read_bytes())
    provenance = dict(provider="generator", authorization="synthetic", source_id="seed3",
                      file=archive.name, sha256=sha(data), stream_sha256=sha(raw))
    inv, pin = record("inventory.json", dict(schema=1, scope="synthetic", sessions={day:provenance}))
    config = ["--day", day, "--frames", str(len(frames)), "--inventory", str(inv), "--pin", pin]
    def launch(name, flags=config, source=archive, program=exe, failure=None, verify=None):
        path = folder/name
        args = ["prefix_oracle.py", str(program), str(source), str(path), *flags]
        if verify is not None:
            args.extend(["--verify", verify])
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", args), redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                oracle.main()
            except SystemExit as e:
                assert failure and e.code and not stdout.getvalue() and failure in stderr.getvalue(), stderr.getvalue()
            else:
                assert not failure and stdout.getvalue().strip() == sha(path.read_bytes())
        assert not path.stat().st_mode & 0o077
        saved = json.loads(path.read_bytes())
        if failure in ("invalid", "infrastructure_failure"):
            assert saved["status"] == failure and "trace_sha256" not in saved
        return saved
    success = launch("matched.json")
    assert success["prefix_sha256"] == sha(b"".join(frames))
    assert success["status"] == "matched" and success["source"]["full_archive_verified"] is False
    assert success["authorized_to_evaluate"] is False and success["mutations"] == len(session.jobs)
    good = sha((folder/"matched.json").read_bytes())
    assert launch("matched.json", verify=good) == success
    launch("matched.json", verify="0"*64, failure="wrong report pin")
    launch("matched.json", failure="refusing")
    edited, changed = record("edited.json", dict(success, mutations=1))
    launch(edited.name, verify=changed, failure="report mismatch")
    launch("eval.json", ["--day", oracle.study.TEST[0], *config[2:]], source=folder/"missing", failure="invalid")
    launch("bad-pin.json", [*config[:-1], "0"*64], failure="invalid")
    launch("short.json", [*config, "--frames", "2000"], failure="invalid")
    launch("empty.json", [*config, "--frames", "3"], failure="invalid")
    inert = folder/"inert"
    inert.write_text("not executable")
    launch("inert.json", program=inert, failure="infrastructure_failure")
    for size in (4096, 8192):
        prefix = folder/f"first-{size}"
        assert len(data) > size
        prefix.write_bytes(data[:size])
        metadata, meta_pin = record(f"record-{size}.json", dict(schema=1, day=day, scope="synthetic",
            provider="generator", authorization="synthetic", source_id="seed3", file=archive.name,
            sha256=sha(data[:size]), status=206, content_range=f"bytes 0-{size-1}/{len(data)}",
            content_length=size))
        flags = [*config[:4], "--range-record", str(metadata), "--pin", meta_pin,
                 "--requested-bytes", str(size)]
        if size > 4096:
            launch("missing-first.json", flags, source=prefix, failure="invalid")
            flags.extend(["--first-sha256", sha(data[:4096])])
        result = launch(f"matched-{size}.json", flags, source=prefix)
        assert result["trace_sha256"] == success["trace_sha256"]
        launch(f"over-{size}.json", [*flags, "--frames", "1000"], source=prefix, failure="invalid")
    archive.write_bytes(data+b"!")
    launch("changed.json", failure="invalid")
    archive.write_bytes(data)
    print("inventory and saved ranges matched, altered inputs, wrong pins and held-out dates rejected")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    executable = Path(sys.argv[1]).resolve()
    differential(executable, 10)
    corruption(executable)
    with tempfile.TemporaryDirectory() as path:
        exercise(executable, Path(path))
