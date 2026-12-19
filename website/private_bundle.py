"""Create or verify the private, portable synthetic source and report bundle."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
import zipfile

from bundle import bundle
from evidence import envelope, study, study_report
from lock_maps import unique_object
from handoff import manuscript, offline_review, require
from source_copy import RENAMES, ROOT

PAPER_FILES = frozenset("""
MANUSCRIPT.md attempts.json configuration.json lifetimes.csv lifetimes.svg paired.svg
sessions.csv utilization.csv witnesses.csv tables/REPORT.md tables/blocks.csv
tables/concentration.svg tables/cost.svg tables/daily.csv tables/effects.svg tables/exclusions.csv
tables/instruments.csv tables/metrics.csv tables/placement.svg tables/report_manifest.json
tables/segments.csv tables/timing_ranges.csv tables/timings.csv tables/transitions.svg
tables/universe.csv tables/workers.svg
""".split())
ROOT_FILES = {"README.txt", "TickTangle.html", "MANIFEST.json"}
LIMIT = 64 * 1024 * 1024
README = """TickTangle private synthetic handoff

Open TickTangle.html in a browser. Study and Handoff contain the generated
paired evaluation and reproducibility record. Handoff also includes the
interactive FIFO examples. Warsaw runs a separate three-map exercise on
generated clocks with frozen assignments. The browser works offline.

Read paper/MANUSCRIPT.md alongside its tables and figures. The study describes
generated sessions. The calendar labels do not identify real market data.

Follow source/README.md to reproduce the C++ and Python work on generated
inputs. SOURCE_MANIFEST.json in source pins that standalone source tree.
MANIFEST.json pins every member of this package.

The local hardware records, imported data, market archives, raw receipts and
compiled binaries are outside this package. See Handoff for the clean build
comparison. Independent review and release authorization are pending.
"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stream_sha(handle):
    digest=hashlib.sha256()
    for block in iter(lambda:handle.read(1024*1024),b""):
        digest.update(block)
    return digest.hexdigest()


def encode(obj):
    return (json.dumps(obj,sort_keys=True,indent=2) + "\n").encode("utf-8")


def safe(name):
    path = PurePosixPath(name)
    return name == path.as_posix() and all(re.fullmatch(r"[a-zA-Z0-9_.-]+",part)
               and part not in (".","..") for part in path.parts)


def check_evidence(html, source_pin, source, paper_record, config, attempts, regenerate=False):
    # Verify the actual embedded bytes. This also catches exports swapped between
    # a preliminary read and serialization, without evaluating any JavaScript.
    marker = b"globalThis.TT_EVIDENCE = "
    require(html.count(marker) == 1, "expected one embedded evidence object")
    script = html.split(marker, 1)[1].split(b"\n", 1)[0]
    require(script.endswith(b";"), "incomplete embedded reports")
    records = json.loads(script[:-1], object_pairs_hook=unique_object)
    require(set(records) == {"study","portfolio"}, "unexpected embedded report")
    def read_report(kind, scope):
        record = records[kind]
        data = json.loads(record["payload"], object_pairs_hook=unique_object)
        require(record == envelope(data) and data["kind"] == kind and data["scope"] == scope
                and type(data["schema"]) is int and data["schema"] == 1, "invalid browser evidence")
        return data

    score = read_report("study","synthetic")
    handoff = read_report("portfolio","private_synthetic_handoff")
    paper = dict(paper_record)
    paper_pin = paper.pop("paper_sha256")
    require(paper["scope"]=="synthetic" and paper_pin==study.digest(paper)
            and paper["config_sha256"]==study.digest(config) and config["inventory"]["scope"]=="synthetic",
            "inconsistent paper or configuration")
    files = source["files"]
    allowed = {RENAMES.get(name,name) for name in (ROOT/"tools/synthetic-files.txt").read_text().splitlines()}
    require(set(source)=={"schema","scope","base_commit","files"} and source["scope"]=="synthetic_source"
            and type(source["schema"]) is int and source["schema"]==1 and set(files)==allowed,
            "source inventory outside synthetic allowlist")
    modules = {k:v for k,v in files.items() if k.startswith(("python/analysis/","python/placement/"))
               and k.endswith(".py")}
    cpp = {k:v for k,v in files.items() if k.startswith(("include/","src/","apps/"))
           and k.endswith((".cpp",".hpp"))}
    require(config["source_commit"]==source["base_commit"] and config["python_sources"]==modules
            and config["native_sources_sha256"]==study.digest(cpp) and config["protocol_sha256"]==files["protocol_v1.txt"]
            and paper["executable_sha256"]==config["executable_sha256"]
            and paper["writers"]=={n:files["pilot/"+n] for n in ("manuscript.py","paper_data.py","paper_figures.py")},
            "study or manuscript source mismatch")
    expected = dict(schema=1,kind="study",scope="synthetic",verified=True,
                    report=score["report"],dates=config["evaluation"],training=config["training"],
                    settings=config["settings"],protocol_sha256=config["protocol_sha256"],
                    **{k:paper[k] for k in ("evaluation_sha256","freeze_sha256","config_sha256")})
    require(study.digest(score)==study.digest(expected), "browser calendar or provenance changed")
    evaluation = dict(kind="evaluation",config=config,valid=True,attempts=attempts["evaluation"],
                      manifest_sha256=paper["evaluation_sha256"])
    if regenerate:
        with tempfile.TemporaryDirectory() as tmp:
            tables = Path(tmp)/"tables"
            study_report.export(tables,score["report"],evaluation,study.TEST,study.SETTINGS)
            generated = {"tables/"+p.name:study.sha(p) for p in tables.iterdir()}
            require(generated == {k:v for k,v in paper["files"].items() if k.startswith("tables/")},
                    "browser report differs from manuscript tables")
    else:
        study_report.validate(score["report"],evaluation,study.TEST,study.SETTINGS)

    primary = score["report"]["2/300"]
    days = {date:{k:day["total"][k] for k in ("eligible","rescues","harms","hash_p","cpu_p","net_per_10000")}
            for date,day in primary["days"].items()}
    summary = {k:primary["summary"][k] for k in ("equal_day_per_10000","daily_range","practical_pass","fairness")}
    pins = handoff["review_sha256"]
    counts = handoff["source_counts"]
    rerun = handoff["rerun"]
    require(set(handoff) in (HANDOFF_FIELDS,HANDOFF_FIELDS|{"builds"})
            and handoff["release_authorized"] is False and handoff["independent_review"] is False
            and handoff["paper_sha256"]==paper_pin and handoff["source_sha256"]==source_pin
            and handoff["files"]==paper["files"] and study.digest(days)==study.digest(handoff["days"])
            and study.digest(summary)==study.digest(handoff["summary"]), "inconsistent handoff evidence")
    require(set(counts)<={"base","local_edit","local_addition"} and sum(counts.values())==len(files)
            and all(type(n) is int and n>=0 for n in counts.values())
            and set(rerun)=={"matching_files","same_environment","same_programs"}
            and rerun["matching_files"]==len(set(offline_review.outputs()))
            and all(type(rerun[k]) is bool for k in ("same_environment","same_programs"))
            and isinstance(pins,list) and len(pins)>=2 and len(set(pins))==len(pins)
            and all(re.fullmatch("[a-f0-9]{64}",pin) for pin in pins), "invalid reproduction record")
    if "builds" in handoff:
        require([b["review_sha256"] for b in handoff["builds"]]==pins, "inconsistent build pins")
        for build in handoff["builds"]:
            require(set(build)=={"system","compiler","python","ctest","python_tests","review_sha256"}
                    and all(type(build[k]) is int and build[k]>0 for k in ("ctest","python_tests"))
                    and all(re.fullmatch(r"[A-Za-z0-9_. -]{1,90}",build[k])
                            for k in ("system","compiler","python")), "invalid build description")


HANDOFF_FIELDS = {"schema","kind","scope","paper_sha256","files","source_sha256","source_counts",
                  "review_sha256","rerun","independent_review","release_authorized","summary","days"}


def inspect(archive, pin):
    with archive.open("rb") as handle:
        require(stream_sha(handle) == pin, "wrong archive pin")
        handle.seek(0)
        with zipfile.ZipFile(handle) as reader:
            index = reader.infolist()
            names = {item.filename for item in index}
            require(len(names)==len(index) and ROOT_FILES <= names and
                    sum(item.file_size for item in index)<=LIMIT and
                    all(safe(item.filename) and item.create_system==3 and
                        item.external_attr>>16==0o100600 and item.date_time==(1980,1,1,0,0,0)
                        for item in index), "unexpected archive entry")
            def read_json(name):
                return json.loads(reader.read(name), object_pairs_hook=unique_object)
            record=read_json("MANIFEST.json")
            require(type(record["schema"]) is int and record["schema"]==1
                    and record["scope"]=="private synthetic handoff"
                    and record["release_authorized"] is False and names-{"MANIFEST.json"}==record["files"].keys(),
                    "invalid bundle inventory")
            require(all(sha(reader.read(name))==digest for name,digest in record["files"].items()),
                    "bundle digest mismatch")
            source=read_json("source/SOURCE_MANIFEST.json")
            files=source["files"]
            require({name for name in names if name.startswith("source/")}==
                    {"source/SOURCE_MANIFEST.json",*("source/"+name for name in files)} and
                    all(record["files"]["source/"+name]==digest for name,digest in files.items()),
                    "incompatible source tree")
            require(names==ROOT_FILES | {"paper/paper.json",*("paper/"+s for s in PAPER_FILES)} |
                    {"source/SOURCE_MANIFEST.json",*("source/"+name for name in files)},
                    "unexpected pinned bundle content")
            paper=read_json("paper/paper.json")
            require(paper["files"]=={name:record["files"]["paper/"+name] for name in PAPER_FILES},
                    "paper file inventory differs")
            check_evidence(reader.read("TickTangle.html"),record["files"]["source/SOURCE_MANIFEST.json"],
                           source,paper,read_json("paper/configuration.json"),read_json("paper/attempts.json"))
    return record


def create(output,source,source_pin,paper,paper_pin,study_export,portfolio_export):
    require(not output.exists() and not output.is_symlink(),"use a fresh archive path")
    source_record=offline_review.verify(source,source_pin)
    paper_record=json.loads((paper/"paper.json").read_bytes())
    require(paper_record.pop("paper_sha256")==paper_pin==manuscript.digest(paper_record)
            and paper_record["scope"]=="synthetic" and paper_record["files"].keys()==PAPER_FILES
            and paper_record["files"]==manuscript.contents(paper), "paper differs from its synthetic manifest")
    reports={"study":study_export,"portfolio":portfolio_export}
    content={"README.txt":README.encode("utf-8"),"TickTangle.html":bundle(reports).encode("utf-8")}
    for root,files,manifest in ((source,source_record["files"],"SOURCE_MANIFEST.json"),
                               (paper,paper_record["files"],"paper.json")):
        prefix="source/" if root==source else "paper/"
        for name in (*files,manifest):
            raw=(root/name).read_bytes()
            if name!=manifest:
                require(sha(raw)==files[name],"source or paper changed while packaging")
            elif root==source:
                require(sha(raw)==source_pin, "source manifest changed while packaging")
            else:
                require(json.loads(raw)==dict(paper_record,paper_sha256=paper_pin), "paper manifest changed while packaging")
            content[prefix+name]=raw
    check_evidence(content["TickTangle.html"],source_pin,source_record,
                   dict(paper_record,paper_sha256=paper_pin),json.loads(content["paper/configuration.json"]),
                   json.loads(content["paper/attempts.json"]),regenerate=True)
    manifest=dict(schema=1,scope="private synthetic handoff",release_authorized=False,
                  files={name:sha(data) for name,data in content.items()})
    content["MANIFEST.json"]=encode(manifest)
    require(sum(map(len,content.values()))<=LIMIT, "private bundle exceeds size cap")
    with zipfile.ZipFile(output,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as writer:
        for name,data in sorted(content.items()):
            require(safe(name),"unexpected path in package")
            info=zipfile.ZipInfo(name)
            info.create_system=3
            info.external_attr=0o100600<<16
            writer.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with output.open("rb") as file:
        pin=stream_sha(file)
    require(inspect(output,pin)==manifest,"package round trip differs")
    return pin


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_subparsers(dest="mode",required=True)
    make=modes.add_parser("create")
    for name in ("output","source","paper","study","portfolio"):
        make.add_argument(name,type=Path)
    for name in ("source","paper"):
        make.add_argument("--"+name+"-pin",required=True)
    verify=modes.add_parser("verify")
    verify.add_argument("archive",type=Path)
    verify.add_argument("--pin",required=True)
    args=parser.parse_args()
    if args.mode=="create":
        print(create(args.output,args.source,args.source_pin,args.paper,args.paper_pin,args.study,args.portfolio))
    else:
        print(len(inspect(args.archive,args.pin)["files"]), "verified files")


if __name__=="__main__":
    main()
