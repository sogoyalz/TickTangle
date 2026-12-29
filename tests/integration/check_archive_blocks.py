"""Cross-check archive timing metadata using generated histories and controlled failures."""
import contextlib
import csv
from copy import deepcopy
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from check_archive_oracle import history

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"pilot"))
import archive_blocks as blocks


def reject(function, reason):
    try:
        function()
    except ValueError as error:
        assert reason in str(error), str(error)
    else:
        raise AssertionError("accepted " + reason)


def generated(root, seed):
    session, end = history(seed)
    raw = b"".join(session.frames)
    path = root/"S120825-v50.txt.gz"
    path.write_bytes(gzip.compress(raw, mtime=0))
    source = dict(file=path.name, source_id=f"generated-{seed}", provider="artificial",
                  authorization="synthetic", sha256=blocks.study.sha(path),
                  stream_sha256=hashlib.sha256(raw).hexdigest())
    manifest = root/"inventory.json"
    blocks.write(manifest, dict(schema=1, scope="synthetic", sessions={"2025-12-08":source}))
    return session, end, path, source


def cases(exe, root):
    total = 0
    seen = set()
    for seed in range(12):
        directory = root/str(seed)
        directory.mkdir()
        session, end, path, source = generated(directory, seed)
        for start, stop, size in ((101, end, 10), (137, session.jobs[-10][3], 11)):
            jobs = [(key,loc,kind) for key,loc,kind,t in session.jobs if start <= t < stop]
            window = dict(begin=start, end=stop, max_jobs=len(jobs), block_jobs=size, max_live=512)
            reference = blocks.reconstruct(path, source, False, **window)
            assert reference["jobs"] == len(jobs)
            assert len(reference["blocks"]) == (len(jobs)+size-1)//size
            for i, expected in enumerate(reference["blocks"]):
                part = jobs[i*size:i*size+size]
                seen.update(kind for _,_,kind in part)
                assert (expected["first_ordinal"], expected["last_ordinal"]) == (part[0][0],part[-1][0])
                assert expected["symbols"] == len({loc for _,loc,_ in part})
                assert expected["jobs"] == len(part)
                for key in blocks.calibration.TYPES:
                    assert expected[key] == sum(kind == key for _,_,kind in part)
                total += 1
            with path.open("rb") as f:
                raw = subprocess.check_output([exe,str(start),str(stop),str(len(jobs)),str(size)],stdin=f)
            # The native order book independently counts live orders, including full reductions.
            rows = list(csv.DictReader(io.StringIO(raw.decode())))
            assert [int(r["initialized_orders"]) for r in rows] == [
                r["initialized_orders"] for r in reference["blocks"]]
            # The shape check must not depend on machine timing or clock resolution.
            for row in rows:
                row.update(active_min_ns="1", active_median_ns="100", active_max_ns="200",
                           empty_median_ns="1")
            blocks.fit(table(rows), reference["blocks"], 7)
    assert seen == set("AFECXDU")
    print("Checked",total,"blocks across 24 windows and 12 generated sessions")


def table(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, blocks.FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def known(root):
    _, end, path, source = generated(root, 37)
    window = dict(begin=101, end=end, max_jobs=137, block_jobs=10, max_live=512)
    expected = blocks.reconstruct(path, source, False, **window)["blocks"]
    assert len(expected) == 14 and expected[0]["initialized_orders"] == 6
    assert expected[0]["first_ordinal"] == 15 and expected[-1]["jobs"] == 7
    rates = dict(zip("AFECXDU", (60,50,25,20,15,30,45)))
    rows = []
    for block in expected:
        ns = sum(rates[t]*block[t] for t in rates)
        rows.append(dict(**block, active_min_ns=ns-1, active_median_ns=ns,
                         active_max_ns=ns+1, empty_median_ns=1))
    fit = blocks.fit(table(rows), expected, 10)
    assert fit["status"] == "within" and fit["training_rank"] == 7
    assert all(abs(fit["costs_ns"][key]-v)<1e-9 for key,v in rates.items())
    changes = (dict(first_ordinal=14), dict(symbols=2), dict(initialized_orders=106), dict(A=9,U=1))
    for change in changes:
        wrong = deepcopy(rows)
        wrong[0].update(change)
        blocks.calibration.evaluate(wrong, 10, 14)
        reject(lambda: blocks.fit(table(wrong), expected, 10), "differs from source")
    reject(lambda: blocks.fit(table(rows[:-1]), expected, 10), "missing timing")
    reject(lambda: blocks.fit(table(rows+rows[-1:]), expected, 10), "unexpected timing")
    reject(lambda: blocks.fit(table(rows).rstrip(), expected, 10), "unfinished")
    reject(lambda: blocks.fit(table(rows).replace(b"jobs", b"symbols", 1), expected, 10), "columns")
    for edit, reason in ((dict(max_jobs=136),"job limit"), (dict(max_live=5),"live order limit"),
                         (dict(begin=end),"invalid archive")):
        reject(lambda: blocks.reconstruct(path, source, False, **dict(window, **edit)), reason)
    reject(lambda: blocks.reconstruct(path, source, True, **window), "session markers")
    raw = gzip.decompress(path.read_bytes())
    ended = root/"ended"
    ended.mkdir()
    for tail, reason in ((b"\0\0", None), (b"\0\0\0", "after the end marker")):
        copy = ended/path.name
        copy.write_bytes(gzip.compress(raw+tail, mtime=0))
        spec = dict(source, sha256=blocks.study.sha(copy), stream_sha256=hashlib.sha256(raw+tail).hexdigest())
        if reason:
            reject(lambda: blocks.reconstruct(copy, spec, False, **window), reason)
            reject(lambda: blocks.study.inspect_source(copy, spec, False), reason)
        else:
            assert blocks.reconstruct(copy, spec, False, **window)["blocks"] == expected
            assert (blocks.study.inspect_source(copy, spec, False)["frames"]
                    == blocks.study.inspect_source(path, source, False)["frames"])
    for kind in ("sha256","stream_sha256"):
        reject(lambda: blocks.reconstruct(path, dict(source,**{kind:"0"*64}), False, **window), "archive")
    print("Verified full-rank costs, four source contradictions, row failures and resource limits")
    return window, rows


def failures(root, exe, window, rows):
    inventory = root/"inventory.json"
    args = dict(inventory=inventory, pin=blocks.study.sha(inventory), executable=exe,
                day="2025-12-08", training=10, **window)
    with patch.object(blocks, "reconstruct", side_effect=AssertionError("opened evaluation session")):
        reject(lambda: blocks.run(root/"future", **dict(args,day="2025-12-16")), "development date")
        reject(lambda: blocks.run(root/"bad-pin", **dict(args,pin="0"*64)), "changed after verification")
    real_run = subprocess.run
    def simulate(command, **options):
        if command[0] != exe:
            return real_run(command, **options)
        options["stdout"].write(data)
        options["stderr"].write(b"captured")
        return subprocess.CompletedProcess(command, code)
    for name, code, data, reason in (("partial",0,table(rows[:-1]),"missing timing"),
                                      ("nonzero",1,table(rows),"native timing failed"),
                                      ("good",0,table(rows),None)):
        output = root/name
        with patch.object(blocks.subprocess, "run", simulate), contextlib.redirect_stdout(io.StringIO()):
            if reason:
                reject(lambda: blocks.run(output, **args), reason)
                assert reason in json.loads((output/"failure.json").read_bytes())["reason"]
                assert not (output/"report.json").exists()
            else:
                pin = blocks.run(output, **args)
        assert (output/"timing.csv").read_bytes() == data
        assert (output/"stderr").read_bytes() == b"captured"
    assert blocks.verify(output, pin)["status"] == "within"
    for key in ("timing.csv","process.json","stderr","blocks.json","plan.json","report.json"):
        path = output/key
        before = path.read_bytes()
        path.write_bytes(before+b" ")
        reject(lambda: blocks.verify(output,pin), "changed")
        path.write_bytes(before)
    print("Verified day exclusion, retained failures, offline regeneration and six tamper cases")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        exe = Path(sys.argv[1]).resolve()
        cases(exe, root)
        window, rows = known(root)
        failures(root, exe, window, rows)
