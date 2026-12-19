"""Challenge the handoff packager with internally rehashed, contradictory exports."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import shutil

from evidence import envelope, study
import private_bundle as package


def check(source, paper, study_path, portfolio_path):
    source_pin = study.sha(source/"SOURCE_MANIFEST.json")
    paper_pin = study.load(paper/"paper.json")["paper_sha256"]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        def create(name, score=study_path, handoff=portfolio_path):
            return package.create(root/name,source,source_pin,paper,paper_pin,score,handoff)
        original = create("original.zip")
        assert original == create("copy.zip")
        for key in ("summary","calendar","release","handoff","counts","extra"):
            source_file = study_path if key in ("summary","calendar") else portfolio_path
            payload = json.loads(study.load(source_file)["payload"])
            if key == "summary":
                payload["report"]["2/300"]["summary"]["equal_day_per_10000"] += 1
            elif key == "calendar":
                payload["dates"].pop()
            elif key == "release":
                payload["release_authorized"] = True
            elif key == "handoff":
                payload["summary"]["practical_pass"] = True
            elif key == "counts":
                payload["rerun"]["matching_files"] += 1
            else:
                payload["local_notes"] = "unapproved field"
            changed = root/(key+".json")
            changed.write_text(json.dumps(envelope(payload)))
            try:
                create(key+".zip",**({"score":changed} if source_file==study_path else {"handoff":changed}))
            except ValueError:
                assert not (root/(key+".zip")).exists(), "failed creation left a package"
            else:
                raise AssertionError("accepted contradictory "+key)
        alternate = root/"source"
        shutil.copytree(source, alternate)
        for name in ("apps/replay_rows.cpp", "private-note.txt"):
            (alternate/name).write_text("unexpected")
            manifest = alternate/"SOURCE_MANIFEST.json"
            record = study.load(source/"SOURCE_MANIFEST.json")
            record["files"][name] = study.sha(alternate/name)
            manifest.write_bytes(package.encode(record))
            if name.endswith(".txt"):
                shutil.copyfile(source/"apps/replay_rows.cpp", alternate/"apps/replay_rows.cpp")
            handoff = json.loads(study.load(portfolio_path)["payload"])
            handoff["source_sha256"] = study.sha(manifest)
            path = root/"changed.json"
            path.write_text(json.dumps(envelope(handoff)))
            try:
                package.create(root/"wrong.zip",alternate,study.sha(manifest),paper,paper_pin,study_path,path)
            except ValueError as error:
                assert ("allowlist" if name.endswith(".txt") else "source mismatch") in str(error), str(error)
                assert not (root/"wrong.zip").exists()
            else:
                raise AssertionError("unmatched or unlisted source accepted")
        print("Reproduced the bundle and rejected six contradictory exports and two invalid source inventories")


if __name__=="__main__":
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("source","paper","study","portfolio"):
        parser.add_argument(key,type=Path)
    args=parser.parse_args()
    check(args.source,args.paper,args.study,args.portfolio)
