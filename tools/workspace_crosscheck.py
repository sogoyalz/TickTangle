"""Optional second-compiler and fixture checks for a sealed private core."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import sys

from workspace import inputs
from workspace_core import (PY, ROOT, Runner, checksum, offline_review, preflight, require,
                            seal, validate, verify_core)


def regenerate(cmd, folder, build):
    # Give the generator a new directory, since its default output is next to its source.
    script = folder/'make_samples.py'
    source = ROOT/'website/make_samples.py'
    shutil.copyfile(source, script)
    require(checksum(source) == checksum(script), 'sample generator copy changed')
    cmd('generate', *PY, script)
    require(checksum(folder/'samples.js') == checksum(ROOT/'website/samples.js'),
            'generated replay samples differ')
    cmd('samples', *PY, 'website/check_samples.py', build/'replay_rows')
    cmd('engine', 'node', 'website/check_engine.cjs', build)
    cmd('rivals', 'node', 'website/check_rivals.cjs', build)
    grid = folder/'grid'
    cmd('matrix', 'node', 'website/visibility_matrix.cjs', 'create', grid)
    cmd('matrix-native', *PY, 'website/check_visibility.py', build, grid)


def crosscheck(folder, pin, out):
    core = verify_core(folder, pin)
    require(preflight(core['environment']['compilers']) == core['environment'], 'changed environment')
    before = inputs('tests')
    driver = checksum(Path(__file__))
    build = folder/'second/tree/build'
    cmd = Runner(out).command
    names = ['lab','calendar','sensitivity','shifts','timing']
    def check(name):
        if name == 'fixtures':
            regenerate(cmd, out, build)
        else:
            cmd(name, *PY, f'website/check_{name}.py', build/'replay_rows')
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(check, ['fixtures', *names]))
    verify_core(folder, pin)
    require(inputs('tests') == before and checksum(Path(__file__)) == driver, 'inputs changed during review')
    return seal(out, dict(kind='crosscheck', core_sha256=pin, inputs=before,
                          driver_sha256=driver,
                          grid=checksum(out/'grid/manifest.json')))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('core', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--pin', required=True)
    parser.add_argument('--verify-pin')
    args = parser.parse_args()
    folder, out = args.core.absolute(), args.output.absolute()
    require(folder.name == 'core' and folder.parent == out.parent and
            out.name.startswith('crosscheck'), 'use a sibling crosscheck folder')
    if args.verify_pin:
        record = validate(out, args.verify_pin, 'crosscheck')
        verify_core(folder, args.pin)
        require(record['core_sha256'] == args.pin and record['inputs'] == inputs('tests') and
                record['driver_sha256'] == checksum(Path(__file__)) and
                record['grid'] == checksum(out/'grid/manifest.json'), 'changed crosscheck')
        print('Second build and generated fixtures verified')
    else:
        # Core is read-only. Runner creates a fresh, exclusive sibling for this check.
        require(folder.parent.stat().st_mode & 0o077 == 0, 'private workspace required')
        print(crosscheck(folder, args.pin, out), flush=True)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError) as error:
        sys.exit(f'crosscheck stopped: {error}')
