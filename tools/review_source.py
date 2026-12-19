"""Collect private review evidence from a pristine, separately pinned synthetic export."""
import argparse
import ast
from collections import Counter
import contextlib
import hashlib
from importlib import metadata
import io
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import subprocess
import tempfile
import zlib

from source_copy import ROOT, RENAMES, export


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def inventory(folder):
    check(folder.is_dir() and not folder.is_symlink(), "expected direct source directory")
    files = set()
    for path in folder.rglob("*"):
        check(not path.is_symlink(), "indirect entry")
        name = path.relative_to(folder).as_posix()
        if path.is_dir():
            check(any(path.iterdir()), "unexpected empty directory")
        else:
            check(path.is_file() and path.stat().st_nlink == 1, "non-regular or linked file")
            files.add(name)
    return files


def verified_copy(folder, pin):
    # Compare against a freshly constrained export. Never take read paths from a submitted manifest.
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp)/"source"
        with contextlib.redirect_stdout(io.StringIO()):
            export(fresh)
        manifest = (fresh/"SOURCE_MANIFEST.json").read_bytes()
        check(sha(manifest)==pin, "expected export pin differs")
        check(inventory(fresh)==inventory(folder), "unexpected or missing files")
        check((folder/"SOURCE_MANIFEST.json").read_bytes()==manifest, "changed manifest")
        record = json.loads(manifest)
        for name,expected in record["files"].items():
            check(sha((folder/name).read_bytes())==expected, "changed source file")
        return record


def installed(name):
    package = metadata.distribution(name)
    notices = {}
    for item in package.files or ():
        if re.match(r"^(license|licence|copying|notice)([._-]|$)",item.name,re.I):
            path = Path(item.locate())
            check(path.is_file(), "missing installed notice")
            notices[str(item)] = sha(path.read_bytes())
    return dict(version=package.version,notices=notices,metadata_license=package.metadata.get("License-Expression"))


def history(revision):
    tree = subprocess.check_output(["git","ls-tree","-r","-z",revision],cwd=ROOT)
    entries = {}
    for entry in tree.rstrip(b"\0").split(b"\0"):
        meta,path = entry.split(b"\t",1)
        entries[path.decode()] = meta.split()[-1].decode()
    return entries


def inspect(folder, pin):
    record = verified_copy(folder,pin)
    revision = record["base_commit"]
    tracked = history(revision)
    reverse = {v:k for k,v in RENAMES.items()}
    files, imports, headers = {}, set(), set()
    for name,expected in record["files"].items():
        raw = (folder/name).read_bytes()
        check(sha(raw)==expected, "source changed during review")
        source = reverse.get(name,name)
        origin = tracked.get(source)
        blob = hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        status = "local_addition" if origin is None else "base" if blob==origin else "local_edit"
        text = raw.decode("utf-8")
        markers = [i for i,line in enumerate(text.splitlines(),1)
                   if re.search(r"copyright|SPDX-|licen[cs]e|adapted from|copied from",line,re.I)]
        files[name] = dict(source=source,sha256=expected,status=status,base_blob=origin,notice_lines=markers)
        if name.endswith(".py"):
            for node in ast.walk(ast.parse(text)):
                if isinstance(node,ast.Import):
                    imports.update(item.name.split(".")[0] for item in node.names)
                if isinstance(node,ast.ImportFrom) and node.module:
                    imports.add(node.module.split(".")[0])
        if name.endswith((".hpp",".cpp")):
            headers.update(re.findall(r"^\s*#\s*include\s*<([^>]+)>",text,re.M))
    import h5py
    deps = {name:installed(name) for name in ("numpy","h5py")}
    check({"numpy","h5py"} <= imports,"expected dependency imports missing")
    check(record==verified_copy(folder,pin),"export changed during review")
    return dict(schema=1,base_commit=revision,manifest_sha256=pin,files=files,
                counts=dict(Counter(f["status"] for f in files.values())),
                python_import_roots=sorted(imports),angle_includes=sorted(headers),
                installed_distributions=deps,python=platform.python_version(),sqlite=sqlite3.sqlite_version,
                hdf5=h5py.version.hdf5_version,python_zlib=zlib.ZLIB_RUNTIME_VERSION,
                scope="private synthetic source inspection",release_authorized=False,
                pending=["Confirm contributors and rights for each source, including local changes",
                         "Review dependency notices, linked libraries and build tools for intended distribution",
                         "Review attribution and every output for disclosure",
                         "Record independent rerun, objections and explicit owner decision"])


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--pin",required=True)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    check(args.folder.resolve() not in args.out.resolve().parents,"write outside the reviewed tree")
    data = (json.dumps(inspect(args.folder,args.pin),sort_keys=True,indent=2)+"\n").encode()
    with args.out.open("xb") as stream:
        stream.write(data)
    check(args.out.read_bytes()==data,"incomplete review file")
    print(sha(data))


if __name__=="__main__":
    main()
