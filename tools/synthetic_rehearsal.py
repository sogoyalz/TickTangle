"""Reproduce the entire synthetic calendar twice without a network connection."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tests/integration"))
from check_placement_sensitivity import scale_archive
from replay_fixture import fixture, synthetic_gzip
from baselines import stable_owner


def calendar(base):
    base.mkdir(mode=0o700)
    inv = dict(schema=1, scope="synthetic", sessions={})
    peer = next(s for s in ("MSFT","NVDA","QQQ","IBM","TEST")
                if stable_owner(s,1729,2)==stable_owner("AAPL",1729,2))
    for i, d in enumerate((8,9,10,11,12,16,17,18)):
        day = date(2025,12,d)
        path = base/day.strftime("S%m%d%y-v50.txt.gz")
        wire = scale_archive(fixture(True, 7).replace(b"MSFT    ", peer.ljust(8).encode()), 270+i*5)
        path.write_bytes(synthetic_gzip(wire))
        inv["sessions"][str(day)] = dict(provider="artificial", authorization="synthetic", file=path.name,
                                         source_id=str(day), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                         stream_sha256=hashlib.sha256(wire).hexdigest())
    (base/"inventory.json").write_text(json.dumps(inv, sort_keys=True))


def tree(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def reproduce(executable, output):
    output.mkdir(mode=0o700)
    calendar(output/"data")
    def cli(*args):
        return subprocess.check_output([sys.executable,"-B",ROOT/"python/analysis/study.py",*args],
                                       text=True).strip()
    common = ["--executable",executable,"--inventory",output/"data/inventory.json"]
    for i in (1,2):
        root = output/str(i)
        root.mkdir()
        pin = cli("freeze",root/"fit",*common)
        result = cli("evaluate",root/"run",*common,"--frozen",root/"fit","--pin",pin)
        cli("verify",root/"run","--pin",result,"--frozen",root/"fit","--freeze-pin",pin)
        cli("render",root/"tables","--frozen",root/"run","--pin",result,
            "--development",root/"fit","--freeze-pin",pin)
    files = tree(output/"1")
    if not files or files != tree(output/"2"):
        raise ValueError("deterministic synthetic artifacts differ")
    (output/"verified.json").write_text(json.dumps(files, sort_keys=True, indent=2)+"\n")
    print(f"Verified {len(files)} deterministic synthetic files in each run.")


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv)!=3:
        raise SystemExit("usage: synthetic_rehearsal.py PATH_TO_REPLAY_ROWS NEW_OUTPUT")
    reproduce(*[Path(arg).resolve() for arg in sys.argv[1:]])
