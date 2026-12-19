"""Check a separately pinned, pristine offline export and reproduce the generated studies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+"\n").encode()


def read(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1
            and path.resolve() == path.absolute(),
            f"expected a direct, unlinked file at {path}")
    return path.read_bytes()


def save(path, data):
    with path.open("xb") as stream:
        stream.write(data)
    require(read(path) == data, "short write")


def inventory(source):
    found = set()
    for folder, dirs, files in os.walk(source, onerror=raise_error):
        require(dirs or files, "empty source directory")
        for name in dirs+files:
            path = Path(folder)/name
            require(not path.is_symlink(), "indirect export entry")
            if name in files:
                found.add(path.relative_to(source).as_posix())
    return found


def raise_error(error):
    raise error


def verify(source, pin, destination=None):
    require(source.is_dir() and not source.is_symlink(), "expected a direct source folder")
    raw = read(source/"SOURCE_MANIFEST.json")
    require(sha(raw) == pin, "wrong export pin")
    record = json.loads(raw)
    require(encode(record) == raw and set(record) == {"schema", "scope", "base_commit", "files"}
            and type(record["schema"]) is int and record["schema"] == 1
            and record["scope"] == "synthetic_source"
            and re.fullmatch("[0-9a-f]{40}", record["base_commit"]), "invalid export manifest")
    files = record["files"]
    required = {"protocol_v1.txt", "CMakeLists.txt", "README.md", "tools/offline_review.py"}
    require(isinstance(files, dict) and required <= files.keys()
            and "SOURCE_MANIFEST.json" not in files, "missing source files")
    # Use paths enumerated from the filesystem, never paths supplied by a receipt.
    names = inventory(source)
    require(names == set(files) | {"SOURCE_MANIFEST.json"}, "missing or unexpected export files")
    for name in sorted(names):
        data = read(source/name)
        require(sha(data) == (pin if name == "SOURCE_MANIFEST.json" else files[name]),
                "changed export file "+name)
        if destination:
            path = destination/name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            save(path, data)
    return record


def commands():
    py = [sys.executable, "-B"]
    replay = "build/replay_rows"
    yield "configure", ["cmake", "-S", ".", "-B", "build", "-G", "Ninja",
                        "-DCMAKE_BUILD_TYPE=Release", "-DPython3_EXECUTABLE="+sys.executable]
    yield "build", ["cmake", "--build", "build", "-j", "3"]
    yield "ctest", ["ctest", "--test-dir", "build", "--no-tests=error", "--output-on-failure"]
    for folder in ("tools", "pilot", "python/oracle"):
        yield folder.split("/")[-1], [*py, "-m", "unittest", "discover", "-s", folder]
    yield "demo", [*py, "pilot/demo.py"]
    yield "skew", [*py, "pilot/skew.py"]
    yield "decimal", [*py, "pilot/decimal_rehearsal.py", "decimal-run"]
    yield "tiny", [*py, "tools/synthetic_rehearsal.py", replay, "rehearsal"]
    yield "traffic", [*py, "pilot/rehearse_traffic.py", replay, "pilot-run"]
    yield "wide", [*py, "pilot/study_stress.py", replay, "wide-run"]
    yield "papers", [*py, "tests/integration/check_manuscript.py", replay, "rehearsal/1",
                     "wide-run", "paper-check"]
    yield "warsaw", [*py, "tests/integration/check_warsaw_study.py",
                     "build/warsaw_quote_replay", "warsaw-check"]
    yield "search", [*py, "tests/integration/check_warsaw_fit.py", "warsaw-check", "warsaw-search.json"]
    sizing = [*py, "python/analysis/study_capacity.py", "sizing", "--inventory",
              "rehearsal/data/inventory.json", "--executable", replay, "--runs", "2"]
    yield "capacity", sizing
    yield "verify-sizing", [*sizing, "--verify-pin"]


def sizing_pin(folder):
    data = read(folder/"capacity.log")
    require(re.fullmatch(rb"[0-9a-f]{64}\n",data), "missing sizing pin")
    return data.decode("ascii").strip()


def sizing_files(folder):
    # Host-dependent measurements are bound to each run and never compared
    # numerically between runs. Check the independent replay log as well.
    pin = sizing_pin(folder)
    require(read(folder/"verify-sizing.log")==read(folder/"capacity.log"), "sizing pin disagreement")
    root = folder/"tree/sizing"
    require({p.name for p in root.iterdir()}=={"capacity.json","development.tsv"}, "unexpected sizing files")
    raw = read(root/"capacity.json")
    body = json.loads(raw)
    require(body.pop("report_sha256")==pin==sha(json.dumps(
        body,sort_keys=True,separators=(",",":"),allow_nan=False).encode("ascii")), "changed sizing report")
    receipt = sha(read(root/"development.tsv"))
    require(body["file_sha256"]==receipt, "changed sizing receipt")
    return {"capacity.json":sha(raw),"development.tsv":receipt}


def outputs():
    yield "decimal-run/verified.json"
    # The two pilot manifests include host-dependent sizing pins. Compare the
    # generated analysis products directly, including compressed job ledgers.
    for stage in ("freeze","first"):
        prefix = "pilot-run/"+stage+"/"
        for name in ("assignments.json","buckets.csv.gz","demand.json","directory.json","exposure.csv",
                     "headroom.csv","inventory.csv","lifetimes.csv","occupancy.json","occupancy.svg",
                     "overlap.json","paired.csv","utilization.csv","removals.csv","session.json",
                     "summary.csv","targets.csv","totals.json","versions.csv.gz","witnesses.json"):
            yield prefix+name
        if stage=="freeze":
            yield prefix+"lock.json"
        else:
            for name in ("decision.md","screen.json","intrinsic.svg","recoverable.svg"):
                yield prefix+name
    for case in ("tiny", "wide"):
        prefix = "paper-check/"+case+"/"
        for name in ("MANUSCRIPT.md", "lifetimes.csv", "sessions.csv", "witnesses.csv", "utilization.csv",
                     "lifetimes.svg", "paired.svg"):
            yield prefix+name
        for name in ("REPORT.md", "daily.csv", "segments.csv", "blocks.csv", "instruments.csv",
                     "exclusions.csv", "metrics.csv", "timings.csv", "timing_ranges.csv", "universe.csv",
                     "concentration.svg", "cost.svg", "effects.svg", "placement.svg",
                     "transitions.svg", "workers.svg"):
            yield prefix+"tables/"+name
    for case in ("study", "training-copy", "evaluation-copy", "zero-exposure"):
        prefix = "warsaw-check/"+case+"/report/"
        yield prefix+"REPORT.md"
        yield prefix+"calendar.csv"
        if case == "study":
            for name in ("daily", "instruments", "sensitivity"):
                yield prefix+name+".csv"


def fingerprints(tree):
    return {name:sha(read(tree/name)) for name in outputs()}


def run(source, pin, out):
    require(source.resolve() not in out.resolve().parents, "keep results outside the export")
    out.mkdir(mode=0o700)
    tree = out/"tree"
    verify(source, pin, tree)
    record = verify(tree, pin)
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "PYTHONOPTIMIZE", "LLVM_PROFILE_FILE"):
        env.pop(key, None)
    env.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    with (out/"steps.jsonl").open("x") as log:
        for name, command in commands():
            if name=="verify-sizing":
                command = [*command,sizing_pin(out)]
            print(name, flush=True)
            path = out/(name+".log")
            print(json.dumps(dict(step=name, command=command)), file=log, flush=True)
            with path.open("xb") as stream:
                process = subprocess.run(command, cwd=tree, env=env, stdout=stream, stderr=subprocess.STDOUT)
            data = read(path)
            print(json.dumps(dict(step=name, exit=process.returncode, sha256=sha(data))), file=log, flush=True)
            require(process.returncode == 0, "failed "+name)
            if name in ("tools", "pilot", "oracle"):
                require(re.search(rb"Ran [1-9][0-9]* tests? in ", data), "empty test suite")
    require(record == verify(source, pin), "source changed during rehearsal")
    for name, expected in {**record["files"], "SOURCE_MANIFEST.json":pin}.items():
        require(sha(read(tree/name)) == expected, "working source changed")
    result = dict(schema=1, scope="private synthetic rerun", source=pin,
                  environment=[platform.platform(), platform.python_version()],
                  program_sha256={name:sha(read(tree/"build"/name))
                                  for name in ("replay_rows", "warsaw_quote_replay", "native_timing")},
                  sizing=sizing_files(out), steps=sha(read(out/"steps.jsonl")), outputs=fingerprints(tree),
                  release_authorized=False)
    save(out/"review.json", encode(result))
    return sha(encode(result))


def compare(left, right, pins):
    require(len(pins) == 2 and not left.samefile(right), "two distinct review folders required")
    records = []
    for folder, pin in zip((left, right), pins):
        raw = read(folder/"review.json")
        require(sha(raw) == pin, "wrong review pin")
        record = json.loads(raw)
        require(record["scope"] == "private synthetic rerun" and record["schema"] == 1
                and record["release_authorized"] is False, "incompatible review")
        log = read(folder/"steps.jsonl")
        require(sha(log) == record["steps"], "changed step ledger")
        steps = [json.loads(line) for line in log.splitlines()]
        required = list(commands())
        require(len(steps) == 2*len(required), "incomplete step ledger")
        for i, (name, _) in enumerate(required):
            start, end = steps[2*i:2*i+2]
            require(start["step"] == end["step"] == name and end["exit"] == 0
                    and sha(read(folder/(name+".log"))) == end["sha256"], "invalid step "+name)
        require(record["sizing"]==sizing_files(folder), "changed sizing sample")
        tree = folder/"tree"
        manifest = read(tree/"SOURCE_MANIFEST.json")
        require(sha(manifest) == record["source"], "changed source manifest")
        for name, expected in json.loads(manifest)["files"].items():
            require(not Path(name).is_absolute() and ".." not in Path(name).parts
                    and sha(read(tree/name)) == expected, "changed working source")
        require(record["program_sha256"] == {name:sha(read(tree/"build"/name))
                for name in ("replay_rows", "warsaw_quote_replay", "native_timing")}, "changed program")
        require(record["outputs"] == fingerprints(tree), "changed generated outputs")
        records.append(record)
    a, b = records
    require(a["source"] == b["source"], "different source exports")
    changes = [name for name in outputs() if a["outputs"][name] != b["outputs"][name]]
    require(not changes, "different generated outputs " + ", ".join(changes))
    return dict(matching_files=len(a["outputs"]), same_environment=a["environment"] == b["environment"],
                same_programs=a["program_sha256"] == b["program_sha256"])


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("verify", "run"):
        p = sub.add_parser(action)
        p.add_argument("source", type=Path)
        p.add_argument("--pin", required=True)
        if action == "run":
            p.add_argument("out", type=Path)
    p = sub.add_parser("compare")
    p.add_argument("left", type=Path)
    p.add_argument("right", type=Path)
    p.add_argument("--pins", nargs=2, required=True)
    args = parser.parse_args()
    if args.action == "verify":
        print(len(verify(args.source, args.pin)["files"]), "verified source files")
    elif args.action == "run":
        try:
            print(run(args.source, args.pin, args.out))
        except Exception as exc:
            print("Rehearsal failed. Retain the attempted directory.", exc, file=sys.stderr)
            raise
    else:
        print(json.dumps(compare(args.left, args.right, args.pins), sort_keys=True))


if __name__ == "__main__":
    main()
