"""Stage only the explicitly listed sources for private, offline rehearsal."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RENAMES = {"tools/SYNTHETIC.md":"README.md", "docs/analysis_protocol_v1.md":"protocol_v1.txt"}
SPECIAL = {"CMakeLists.txt","configs/placement.synthetic.lock.json","tools/synthetic_rehearsal.py",
           "tools/host_preflight.py","tools/test_preflight.py","tools/offline_review.py",
           "tools/test_offline_review.py",*RENAMES}


def export(target):
    target.mkdir(mode=0o700)
    files = {}
    for name in (ROOT/"tools/synthetic-files.txt").read_text().splitlines():
        src = ROOT/name
        if (name not in SPECIAL and not re.fullmatch(
                r"(apps|benchmarks|include|src|python|tests|pilot)/([a-zA-Z0-9_]+/)*[a-zA-Z0-9_]+\.(cpp|hpp|py)",name)):
            raise ValueError("unexpected source path")
        dest = RENAMES.get(name,name)
        if dest in files or src.resolve(strict=True)!=src or not src.is_file():
            raise ValueError("duplicate or indirect source")
        data = src.read_bytes()
        if any(word in data for word in (b"\x00", b"/Users/", b"/home/", b"PRIVATE KEY-----", b"results/")):
            raise ValueError(f"inspect potentially local content in {name}")
        data.decode("utf-8")
        path = target/dest
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as out:
            out.write(data)
        files[dest] = hashlib.sha256(data).hexdigest()
    revision = subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    obj = dict(schema=1, scope="synthetic_source", base_commit=revision, files=files)
    raw = (json.dumps(obj,indent=2,sort_keys=True)+"\n").encode()
    (target/"SOURCE_MANIFEST.json").write_bytes(raw)
    print(len(files),hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    os.umask(0o077)
    export(Path(sys.argv[1]))
