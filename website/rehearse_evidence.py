"""Generate, verify and package both synthetic evidence workflows."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import tempfile

from bundle import bundle
from evidence import ROOT, envelope, native_projection, study_projection, study, require

STAGES = ("native", "study")
PRODUCTS = ("attempts.json", "TickTangle.html")


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)


def direct_hash(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1,
            f"missing or indirect evidence file {path.name}")
    return study.sha(path)


def plan(build):
    programs = {}
    for name in ("native_probe_matrix", "native_clock_probe", "replay_rows"):
        require((build/name).is_file() and os.access(build/name, os.X_OK), f"missing executable {name}")
        programs[name] = study.sha(build/name)
    sources = [ROOT/"docs/analysis_protocol_v1.md"]
    for directory in ("pilot", "python", "tests/integration", "website"):
        sources.extend((ROOT/directory).rglob("*.py"))
    for extension in ("js", "html", "css", "svg"):
        sources.extend((ROOT/"website").glob("*."+extension))
    files = {str(p.relative_to(ROOT)): study.sha(p) for p in sources}
    return dict(schema=1, scope="synthetic", programs=programs, build=str(build),
                python=sys.executable, version=sys.version, platform=platform.platform(),
                source_sha256=hashlib.sha256(encoded(files)).hexdigest())


def snapshot(folder):
    files = {}
    require(folder.is_dir() and not folder.is_symlink(), "missing or indirect run directory")
    for path in folder.rglob("*"):
        require(not path.is_symlink(), "indirect run entry")
        if not path.is_dir():
            files[str(path.relative_to(folder))] = direct_hash(path)
    evidence = dict(files=files, log=direct_hash(folder.with_suffix(".log")))
    return hashlib.sha256(encoded(evidence)).hexdigest()


def project(name, folder):
    if name == "native":
        ledger = folder/"launches.jsonl"
        pins = {}
        for schedule in ("aligned", "staggered"):
            path = folder/schedule/"report.json"
            pins[schedule] = direct_hash(path) if path.is_file() else None
        return native_projection(folder, direct_hash(ledger), pins)
    freeze = study.load(folder/"fit/manifest.json")
    evaluation = study.load(folder/"run/manifest.json")
    return study_projection(folder/"fit", freeze["manifest_sha256"],
                            folder/"run", evaluation["manifest_sha256"])


def launch(name, build, folder, lock):
    args = ([ROOT/"python/analysis/native_experiment.py", build] if name == "native"
            else [ROOT/"pilot/study_stress.py", build/"replay_rows"])
    with folder.with_suffix(".log").open("xb") as log:
        # The child holds the lock too, even if the coordinator is killed.
        process = subprocess.Popen([sys.executable, "-B", *args, folder], start_new_session=True,
                                   stdout=log, stderr=log, pass_fds=(lock.fileno(),))
        try:
            return process.wait()
        except BaseException:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait()
            raise


def save(output, state):
    atomic(output/"journal.json", encoded(envelope(state)))


def restore(output, identity):
    path = output/"journal.json"
    direct_hash(path)
    record = study.load(path)
    state = json.loads(record["payload"])
    require(record == envelope(state) and state["plan"] == identity, "journal or run configuration changed")
    counts = dict.fromkeys(STAGES, 0)
    done = set()
    for item in state["history"]:
        name = item["stage"]
        require(name in STAGES and name not in done, "invalid attempt order")
        counts[name] += 1
        require(item["folder"] == attempt_name(name, counts[name]), "invalid attempt folder")
        if item["status"] == "running":
            require(item is state["history"][-1], "invalid pending attempt")
            item["status"] = "interrupted"
        elif item["status"] == "complete":
            require(item["runner_exit"] == 0 and snapshot(output/item["folder"]) == item["raw_sha256"]
                    and direct_hash(output/(name+".json")) == item["export_sha256"],
                    f"{name} evidence changed")
            done.add(name)
        else:
            require(item["status"] in ("failed", "interrupted"), "unknown attempt state")
            if "export_sha256" in item:
                require(snapshot(output/item["folder"]) == item["raw_sha256"]
                        and direct_hash(output/(item["folder"]+".diagnostic.json")) == item["export_sha256"],
                        "failed diagnostic changed")
    if "products" in state:
        require(done == set(STAGES) and state["products"] == products(output), "final outputs changed")
    return state


def attempt_name(name, number):
    return name if number == 1 else f"{name}-{number:03d}"


def products(output):
    return {name:direct_hash(output/name) for name in PRODUCTS}


def execute(build, output, resume, lock):
    identity = plan(build)
    state = restore(output, identity) if resume else dict(plan=identity, history=[])
    history = state["history"]
    reports, attempts = {}, {}
    for name in STAGES:
        prior = [row for row in history if row["stage"] == name]
        path = output/(name+".json")
        if prior and prior[-1]["status"] == "complete":
            item = prior[-1]
            reports[name] = path
        else:
            folder = output/attempt_name(name, len(prior)+1)
            require(not folder.exists() and not folder.is_symlink(), "attempt folder already used")
            item = dict(stage=name, folder=folder.name, status="running")
            history.append(item)
            save(output, state)
            try:
                item["runner_exit"] = launch(name, build, folder, lock)
                raw = snapshot(folder)
                payload = project(name, folder)
                require(raw == snapshot(folder), "runner files changed during verification")
                result = envelope(payload)
                valid = (payload["verified"] if name == "study" else all(
                    row["status"] != "infrastructure_failure" for row in payload["schedules"]))
                success = valid and item["runner_exit"] == 0
                if not success:
                    path = output/(folder.name+".diagnostic.json")
                atomic(path, encoded(result))
                item.update(evidence_sha256=result["sha256"], raw_sha256=raw, export_sha256=direct_hash(path))
                reports[name] = path
                item["status"] = "complete" if success else "failed"
            except (OSError, ValueError, KeyError, TypeError) as error:
                item.update(status="failed", reason=str(error))
            save(output, state)
        attempts[name] = {k:item[k] for k in ("runner_exit","evidence_sha256","reason") if k in item}
    require(plan(build) == identity, "source, executable or environment changed during run")
    complete = {i["stage"] for i in history if i["status"] == "complete"} == set(STAGES)
    if "products" not in state:
        html = bundle(reports).encode()
        # A previous stage can have been modified while the next stage ran.
        require(restore(output, identity) == state, "run history changed during verification")
        atomic(output/"TickTangle.html", html)
        atomic(output/"attempts.json", encoded(attempts))
        if complete:
            state["products"] = products(output)
        save(output, state)
    print(output/"TickTangle.html")
    print(json.dumps(attempts, sort_keys=True))
    return 0 if complete else 1


def run(build, output, resume=False):
    if not resume:
        output.mkdir(mode=0o700)
    require(output.is_dir() and not output.is_symlink() and output.stat().st_mode & 0o077 == 0,
            "expected a private, direct run directory")
    if resume:
        direct_hash(output/".run.lock")
    with (output/".run.lock").open("rb" if resume else "xb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("another run is active") from error
        return execute(build, output, resume, lock)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--resume", action="store_true", help="verify completed stages and retry unfinished ones")
    args = parser.parse_args()
    raise SystemExit(run(args.build.resolve(), args.output.absolute(), args.resume))
