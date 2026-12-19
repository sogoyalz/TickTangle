"""Adversarial checks for private source inventory. Use a pristine synthetic copy."""
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from review_source import inspect, verified_copy


def exercise(folder, pin):
    record = inspect(folder,pin)
    assert record["release_authorized"] is False and record["pending"]
    assert sum(record["counts"].values())==len(record["files"])
    assert record["files"]["protocol_v1.txt"]["source"]=="docs/analysis_protocol_v1.md"
    assert record["files"]["README.md"]["source"]=="tools/SYNTHETIC.md"
    assert {"numpy","h5py"} <= set(record["python_import_roots"])
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp)/"tree"
        shutil.copytree(folder,copy)
        def reject(reason, key=pin):
            try:
                verified_copy(copy,key)
            except ValueError as exc:
                assert reason in str(exc),str(exc)
            else:
                raise AssertionError("accepted "+reason)
        reject("pin","0"*64)
        path = copy/"extra"
        path.write_text("unexpected")
        reject("unexpected")
        path.unlink()
        path.symlink_to("README.md")
        reject("indirect")
        path.unlink()
        for name,reason in (("CMakeLists.txt","changed source"),("SOURCE_MANIFEST.json","changed manifest")):
            path = copy/name
            old = path.read_bytes()
            path.write_bytes(old+b" ")
            reject(reason)
            path.write_bytes(old)
        (copy/"README.md").unlink()
        reject("missing")
    print("Verified source inventory, pin, local origin and six negative controls")


if __name__=="__main__":
    exercise(Path(sys.argv[1]),sys.argv[2])
