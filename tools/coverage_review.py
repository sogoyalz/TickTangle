"""Reconcile executable-local LLVM counters against the complete build."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

IGNORE = "tests/|/opt/|/usr/|/Library/"
ROOT = Path(__file__).resolve().parents[1]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def llvm(program, *args, diagnostics=None, discard_debug_output=False):
    command = [program] if shutil.which(program) else ["xcrun",program]
    # llvm-cov report -dump can emit non-text debug output. The counters
    # come from JSON export and the complete warning inventory is on stderr.
    stdout = subprocess.DEVNULL if discard_debug_output else subprocess.PIPE
    proc = subprocess.run([*command,*args],text=True,stdout=stdout,stderr=subprocess.PIPE,check=True)
    if diagnostics is None:
        require(not proc.stderr,proc.stderr)
    else:
        diagnostics.extend(proc.stderr.splitlines())
    return proc.stdout


def coverage(data):
    """Compare underlying function regions, including template instantiations.
    File-level LLVM totals remain the denominator, never a sum across binaries.
    """
    sources = {f["filename"] for f in data["files"]}
    hits = {}
    def add(key,value):
        require(key not in hits and type(value) is int and value>=0,"invalid coverage counter")
        hits[key] = value
    for fn in data["functions"]:
        paths = fn["filenames"]
        if paths[0] not in sources:
            continue
        require(len(paths)==1,"unsupported multi-file expansion")
        key = (str(Path(paths[0]).relative_to(ROOT)),fn["name"])
        add((*key,"entry"),fn["count"])
        for i,r in enumerate(fn["regions"]):
            add((*key,"region",i,*r[:4],*r[5:]),r[4])
        for i,r in enumerate(fn["branches"]):
            for arm in (0,1):
                add((*key,"branch",i,arm,*r[:4],*r[6:]),r[4+arm])
    require(hits,"empty coverage")
    return hits


def match(names, candidates):
    choices = [name for name,mapped in candidates.items() if names and names<=mapped]
    require(len(choices)==1,"profile has no unique executable")
    return choices[0]


def hit_map(exes, profile, diagnostics=None):
    args = [item for exe in exes for item in ("-object",exe)]
    args += ["-ignore-filename-regex="+IGNORE,"-instr-profile="+str(profile)]
    warnings = [] if diagnostics is not None else None
    exported = json.loads(llvm("llvm-cov","export",*args,diagnostics=warnings))
    if diagnostics is not None:
        # Parallel debug dumps varied byte for byte on identical inputs and
        # one process aborted. Serialize only the diagnostic pass.
        llvm("llvm-cov","report","-dump","--num-threads=1",*args,
             diagnostics=diagnostics,discard_debug_output=True)
        require(warnings == diagnostics[:1],"different report diagnostics")
    data, = exported["data"]
    totals = {k:{field:data["totals"][k][field] for field in ("count","covered")}
              for k in ("lines","branches","regions","instantiations")}
    return coverage(data),totals


def check_diagnostics(local, messages, emitted):
    if not messages:
        return
    missing = sorted(name for record in local.values() for name in record["without_counters"])
    require(len(messages)>1 and messages[0]==f"warning: {len(messages)-1} functions have mismatched data",
            "unexpected LLVM warning")
    reported = []
    for line in messages[1:]:
        found = re.fullmatch(r"hash-mismatch: No profile record found for '([^']+)' with hash = 0x0",line)
        require(found and found[1] in emitted,"unexpected profile mismatch")
        reported.append(found[1])
    require(sorted(reported)==missing,"unexplained counter mismatch")


def inventory(build,profiles):
    bins = {f.name:f for f in sorted(build.iterdir()) if f.is_file() and os.access(f,os.X_OK)}
    groups = defaultdict(list)
    for p in sorted(profiles.iterdir()):
        m = re.fullmatch(r"([0-9]+_[0-9]+)-[0-9]+\.profraw",p.name)
        require(m and p.is_file() and not p.is_symlink() and p.stat().st_size,"invalid raw profile")
        groups[m[1]].append(p)
    require(len(bins)==len(groups)>0,"missing or extra instrumented program")
    return bins,groups


def review(build, profiles, dest):
    bins,groups = inventory(build,profiles)
    raw = [p for group in groups.values() for p in group]
    inputs = {path:sha(path) for path in [*bins.values(),*raw]}
    shapes = {}
    for name,exe in bins.items():
        data = json.loads(llvm("llvm-cov","export",exe,"-empty-profile"))["data"]
        shapes[name] = {f["name"] for unit in data for f in unit["functions"]}
    local,union,emitted = {},{},set()
    with tempfile.TemporaryDirectory() as tmp:
        prof = Path(tmp)/"one.profdata"
        for module,paths in groups.items():
            llvm("llvm-profdata","merge",*paths,"-o",prof)
            dump = llvm("llvm-profdata","show","--all-functions","--text",prof)
            names = set(re.findall(r"^([^\n]+)\n# Func Hash:",dump,re.M))
            name = match(names,shapes)
            emitted.update(names)
            require(name not in local,"duplicate program")
            hit,totals = hit_map([bins[name]],prof)
            local[name] = dict(module=module,raw_profiles=len(paths),binary_sha256=inputs[bins[name]],
                               without_counters=sorted(shapes[name]-names),**totals)
            for k,v in hit.items():
                union[k] = union.get(k,0) + v
        require(set(local)==set(bins),"missing coverage")
        diagnostics = []
        llvm("llvm-profdata","merge",*raw,"-o",prof)
        merged,totals = hit_map(bins.values(),prof,diagnostics)
    (dest/"combined-warnings.txt").write_text("".join(line+"\n" for line in diagnostics))
    mismatches = [list(k)+[union.get(k),merged.get(k)] for k in sorted(set(union)|set(merged))
                  if union.get(k)!=merged.get(k)]
    (dest/"differences.json").write_text(json.dumps(mismatches)+"\n")
    check_diagnostics(local,diagnostics,emitted)
    require(not mismatches,"local and combined coverage counters differ")
    require(inventory(build,profiles)==(bins,groups) and all(sha(path)==h for path,h in inputs.items()),
            "coverage inputs changed")
    shape = hashlib.sha256(json.dumps(sorted(union),separators=(',',':')).encode()).hexdigest()
    result = dict(schema=1,counter_shape=shape,programs=local,reconciled_counters=len(union),combined_diagnostics=diagnostics,
                  raw_profiles={p.name:inputs[p] for p in raw},ignored=IGNORE,
                  checker_sha256=sha(Path(__file__)),**totals)
    (dest/"missed.json").write_text(json.dumps([k for k in sorted(union) if not union[k]],indent=1)+"\n")
    (dest/"review.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    return totals


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("build","profiles","output"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700)
    try:
        print(review(args.build,args.profiles,args.output))
    except Exception as exc:
        if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
            (args.output/"failure.stderr").write_text(exc.stderr)
        (args.output/"failure.txt").write_text(str(exc)+"\n")
        raise
