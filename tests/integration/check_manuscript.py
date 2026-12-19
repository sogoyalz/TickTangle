"""Reconstruct both generated reports and challenge their inputs and output pins."""
import csv
from pathlib import Path
import re
import shutil
import sys
from unittest.mock import patch
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"pilot"))
import manuscript
from paper_data import study, digest


def rows(folder, name):
    with (folder/(name+".csv")).open(newline="") as source:
        return list(csv.DictReader(source))


def reject(reason, fn, *args):
    try:
        fn(*args)
    except ValueError as exc:
        assert reason in str(exc), str(exc)
        return
    raise AssertionError("accepted "+reason)


def check(executable, base, dest, wide):
    fit, run = base/"fit",base/"run"
    # Only for generated fixtures. Real studies require independently retained pins.
    pins = [study.load(folder/"manifest.json")["manifest_sha256"] for folder in (fit,run)]
    args = (executable,fit,run,*pins,dest)
    pin = manuscript.build(*args)
    assert manuscript.verify(*args,pin) == pin
    text = (dest/"MANUSCRIPT.md").read_text()
    assert "Synthetic rehearsal" in text and "No market result" in text
    assert ("daily loss over 1" if wide else "decision is unavailable") in text
    for name in re.findall(r'\]\(([^)]+)\)',text):
        assert (dest/name).is_file() and not Path(name).is_absolute() and ".." not in Path(name).parts
    for svg in dest.rglob("*.svg"):
        assert ElementTree.parse(svg).getroot().tag.endswith("}svg")
    sessions = rows(dest,"sessions")
    assert [s["day"] for s in sessions] == list(study.DEV)+list(study.TEST)
    hist = rows(dest,"lifetimes")
    expected = [(500,1728),(9500,1722),(450,1800),(9550,1794),(600,1872),(9400,1866)] if wide else [
                (1180,1),(1200,1),(1220,1)]
    assert [(int(r["lifetime_ns"]),int(r["frequency"])) for r in hist] == expected
    assert sum(int(r["frequency"]) for r in hist) == (10782 if wide else 3)
    usage = rows(dest,"utilization")
    assert len(usage)==12
    for session in sessions[5:]:
        day = session["day"]
        total = 0
        for r in hist:
            if r["day"]==day:
                total += int(r["frequency"])
                assert int(r["cumulative"])==total and r["eligible"]==session["eligible"]
        assert total == int(session["eligible"])
        for arm in ("hash","cpu"):
            group = [r for r in usage if r["day"]==day and r["arm"]==arm]
            assert sorted(r["worker"] for r in group)==["0","1"]
            assert sum(int(r["full_session_jobs"]) for r in group)==int(session["jobs"])
            for r in group:
                busy = int(r["full_session_jobs"])*300 if wide else 0
                assert int(r["regular_busy_ns"])==busy
                assert float(r["regular_busy_fraction"])==busy/23400000000000
    examples = rows(dest,"witnesses")
    assert sorted(r["transition"] for r in examples)==(["harms","rescues"] if wide else ["rescues"])
    for r in examples:
        own,h,c,n = (int(r[k+"_ns"]) for k in ("own","hash","cpu","deadline"))
        assert (own <= c < n <= h) if r["transition"]=="rescues" else (own <= h < n <= c)
    return args,pin


def attacks(args, pin):
    exe,fit,run,fp,ep,dest = args
    root = dest.parent
    reject("incorrect pin",manuscript.verify,*args,"0"*64)
    reject("manifest pin",manuscript.build,exe,fit,run,"0"*64,ep,root/"bad-pin")
    changed = root/"changed"
    shutil.copytree(run,changed)
    manifest = study.load(changed/"manifest.json")
    def trial(name, reason):
        manifest.pop("manifest_sha256")
        manifest["manifest_sha256"] = digest(manifest)
        (changed/"manifest.json").write_bytes(study.canonical(manifest))
        reject(reason,manuscript.build,exe,fit,changed,fp,manifest["manifest_sha256"],root/name)
    manifest["valid"] = False
    trial("incomplete","complete pinned run")
    shutil.copyfile(run/"manifest.json",changed/"manifest.json")
    manifest["valid"] = True
    paired = changed/"paired.json"
    report = study.load(paired)
    report["2/300"]["days"][study.TEST[0]]["timings"]["hash"]["jobs"]["wait_ns"]["p50"] += 1
    paired.write_bytes(study.canonical(report))
    reject("inventory changed",manuscript.build,exe,fit,changed,fp,ep,root/"digest")
    manifest["outputs"]["paired.json"] = study.sha(paired)
    trial("rebound","unreconciled paired cell")
    for name in ("bad-pin","incomplete","digest","rebound"):
        assert not (root/name/"paper.json").exists()
        assert study.load(root/name/"failure.json")["status"] == "invalid"
    copy = root/"altered"
    shutil.copytree(dest,copy)
    verify = lambda p: manuscript.verify(*args[:-1],copy,p)
    (copy/"extra").write_bytes(b"x")
    reject("changed paper",verify,pin)
    (copy/"extra").unlink()
    (copy/"alias").symlink_to("paired.svg")
    reject("indirect paper",verify,pin)
    (copy/"alias").unlink()
    md = copy/"MANUSCRIPT.md"
    md.write_bytes(md.read_bytes()+b"Altered\n")
    reject("changed paper",verify,pin)
    body = study.load(copy/"paper.json")
    body["files"][md.name] = study.sha(md)
    body.pop("paper_sha256")
    body["paper_sha256"] = digest(body)
    (copy/"paper.json").write_bytes(study.canonical(body)+b"\n")
    reject("independent regeneration differs",verify,body["paper_sha256"])


if __name__=="__main__":
    exe,small,large,root = map(Path,sys.argv[1:])
    root.mkdir(mode=0o700)
    with patch.object(study,"receipt",side_effect=AssertionError("replayed archive")), \
         patch.object(study,"inspect_source",side_effect=AssertionError("read archive")):
        attacks(*check(exe,small,root/"tiny",False))
        check(exe,large,root/"wide",True)
    print("Both manuscripts regenerated. Altered inputs, rebound summaries and changed papers rejected.")
