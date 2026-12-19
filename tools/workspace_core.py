"""Private, generated-only build stages shared by the workspace commands."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import offline_review
import review_source
from source_copy import ROOT

PY = [sys.executable, '-B']
require = offline_review.require


def checksum(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1,
            f"missing or indirect file {path}")
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            digest.update(block)
    return digest.hexdigest()


def inventory(folder, exclude=()):
    """Hash only actual local paths, never paths from an input manifest."""
    require(folder.is_dir() and folder.resolve() == folder.absolute(), "indirect result directory")
    files = {}
    for base, dirs, names in os.walk(folder, onerror=offline_review.raise_error):
        for name in dirs:
            require(not (Path(base)/name).is_symlink(), "linked output directory")
        for name in names:
            path = Path(base)/name
            key = path.relative_to(folder).as_posix()
            if key not in exclude:
                files[key] = checksum(path)
    return files


def seal(folder, record):
    record = dict(record, schema=1, release_authorized=False, files=inventory(folder))
    raw = offline_review.encode(record)
    offline_review.save(folder/'receipt.json', raw)
    return offline_review.sha(raw)


def validate(folder, pin, kind):
    raw = offline_review.read(folder/'receipt.json')
    require(offline_review.sha(raw) == pin, "receipt does not match independent pin")
    record = json.loads(raw)
    require(raw == offline_review.encode(record) and record['kind'] == kind and
            record['schema'] == 1 and record['release_authorized'] is False,
            "invalid private workspace receipt")
    actual = inventory(folder, {'receipt.json'})
    require(actual == record['files'], "changed or incomplete "+kind+" inventory")
    return record


def environment():
    env = os.environ.copy()
    for key in ('PYTHONPATH', 'PYTHONHOME', 'PYTHONOPTIMIZE', 'LLVM_PROFILE_FILE',
                'EXPECTED', 'SNAPSHOTS', 'NODE_OPTIONS', 'CTEST_PARALLEL_LEVEL'):
        env.pop(key, None)
    env.update(PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1')
    return env


def tool(name):
    path = shutil.which(name)
    require(path is not None, f"missing executable {name}")
    return str(Path(path).absolute())


def preflight(compilers):
    require(sys.version_info >= (3, 9) and __debug__, 'use Python 3.9+ with assertions enabled')
    programs = {k:tool(k) for k in ('cmake','ninja','ctest','node','git','python3')}
    env = environment()
    def capture(args):
        return subprocess.check_output(args, text=True, cwd=ROOT, env=env).strip()
    packages = capture([*PY, '-c', "import numpy,h5py;print(numpy.__version__,h5py.__version__)"])
    node = capture([programs['node'], '-e',
                    "if(!globalThis.crypto?.subtle||!globalThis.atob)process.exit(1);console.log(process.version)"])
    return dict(python=sys.executable, version=platform.python_version(), system=platform.platform(),
                packages=packages, node=node, cmake=capture(['cmake','--version']).splitlines()[0],
                commit=capture(['git','rev-parse','HEAD']), tools=programs,
                compilers=[tool(c) for c in compilers])


class Runner:
    """One fresh stage directory. Keep a start record even on abrupt interruption."""
    def __init__(self, folder):
        self.folder = folder
        folder.mkdir(mode=0o700)
        (folder/'logs').mkdir(mode=0o700)

    def command(self, name, *args, **env):
        path = self.folder/'logs'/(name+'.log')
        ledger = self.folder/'logs'/(name+'.jsonl')
        argv = list(map(str, args))
        print(name, flush=True)
        with ledger.open('x') as log:
            def add(**entry):
                print(json.dumps(entry, sort_keys=True), file=log, flush=True)
            add(step=name, command=argv, overrides=env)
            try:
                with path.open('xb') as stream:
                    proc = subprocess.run(argv, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT,
                                          env={**environment(), **env})
                pin = checksum(path)
            except BaseException as error:
                add(status='interrupted' if isinstance(error, KeyboardInterrupt) else 'error',
                    reason=str(error))
                raise
            add(status='complete' if not proc.returncode else 'failed', exit=proc.returncode, sha256=pin)
        require(proc.returncode == 0, f"{name} failed, see {path}")
        return path


def last_line(path):
    return offline_review.read(path).decode().splitlines()[-1]


def prepare(folder, compilers):
    info = preflight(compilers)
    runner = Runner(folder)
    cmd = runner.command
    source = folder/'source'
    source_pin = last_line(cmd('source', *PY, 'tools/source_copy.py', source)).split()[1]
    offline_review.verify(source, source_pin)
    cmd('source-review', *PY, 'tools/review_source.py', source, '--pin', source_pin,
        '--out', folder/'review.json')
    def run(pair):
        name, compiler = pair
        log = cmd(name, sys.executable, '-I', '-B', 'tools/offline_review.py', 'run',
                  source, folder/name, '--pin', source_pin, CXX=compiler)
        return last_line(log)
    with ThreadPoolExecutor(max_workers=2) as pool:
        pins = list(pool.map(run, zip(('first','second'), info['compilers'])))
    comparison = offline_review.compare(folder/'first', folder/'second', pins)
    require(info == preflight(compilers), 'environment changed during the build')
    review_source.verified_copy(source, source_pin)
    return seal(folder, dict(kind='core', source=source_pin, environment=info,
                             reviews=pins, comparison=comparison))


def verify_core(folder, pin):
    record = validate(folder, pin, 'core')
    review_source.verified_copy(folder/'source', record['source'])
    comparison = offline_review.compare(folder/'first', folder/'second', record['reviews'])
    require(comparison == record['comparison'], 'clean build comparison changed')
    return record
