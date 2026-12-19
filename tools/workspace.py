"""Rebuild, test, recover and verify the private TickTangle workspace without market inputs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from zipfile import ZipFile

from workspace_core import (PY, ROOT, Runner, checksum, last_line, offline_review,
                            preflight, prepare, require, seal, validate, verify_core)

STAGES = ('core', 'measure', 'tests', 'product', 'browser')
ARCHIVE = 'TickTangle-private.zip'
HTML = 'TickTangle.html'


def inputs(kind):
    # Core binds the native and analysis sources. Add the relevant UI and tooling here.
    web = ROOT/'website'
    files = [ROOT/'tools'/name for name in ('workspace_core.py', 'source_copy.py',
                                            'synthetic-files.txt', 'review_source.py')]
    if kind == 'measure':
        files.extend([web/'evidence.py', web/'handoff.py', ROOT/'tools/replay_cost.py', ROOT/'tools/warmup.py'])
    else:
        files.extend(p for p in web.iterdir() if p.suffix in
                     ('.js', '.cjs', '.html', '.css', '.svg', '.py') and
                     (kind == 'browser' or not ('browser' in p.name or
                                                p.name in ('check_evidence.cjs', 'check_handoff.cjs'))))
        files.extend(ROOT/'tools'/name for name in ('test_workspace.py', 'probe_comparison.py',
                                                   'test_probe_comparison.py', 'boundary_review.py', 'test_boundary_review.py'))
    return {p.relative_to(ROOT).as_posix(): checksum(p) for p in files}


def read(path):
    return json.loads(offline_review.read(path))


def measure(cmd, dest, paths, core):
    build = paths['core']/'first/tree/build'
    native, repeat, host = dest/'native', dest/'repeat', dest/'host.json'
    cmd('host', *PY, 'tools/host_preflight.py', host)
    cmd('native', *PY, 'python/analysis/native_experiment.py', build, native)
    pins = [checksum(native/schedule/'report.json') for schedule in ('aligned','staggered')]
    cmd('export-native', *PY, 'website/evidence.py', 'native', native, dest/'native.json',
        '--launch-pin', checksum(native/'launches.jsonl'), '--aligned-pin', pins[0], '--staggered-pin', pins[1])
    log = cmd('repeat', *PY, 'pilot/native_repeat.py', 'launch', build, native, repeat, '--pins', *pins)
    pin = last_line(log)
    cmd('review', *PY, 'pilot/native_repeat.py', 'review', build, native, repeat,
        '--attempt-pin', pin, '--output', dest/'review')
    cost = dest/'replay-cost'
    cost_pin = last_line(cmd('replay-cost', *PY, 'tools/replay_cost.py', build, cost))
    warmup = dest/'warmup'
    warmup_pin = last_line(cmd('warmup', *PY, 'tools/warmup.py', build, warmup))
    cmd('hardware', *PY, 'website/handoff.py', 'hardware', build, native, repeat, host,
        dest/'hardware.json', '--attempt-pin', pin, '--host-pin', checksum(host), '--profile', cost, '--profile-pin', cost_pin,
        '--warmup', warmup, '--warmup-pin', warmup_pin)
    review = read(dest/'review/review.json')
    require(review['transfer_qualified'] is False and len(review['rows']) == 16, 'missing repeat gates')
    return dict(transfer_qualified=False, gates=len(review['rows']), cost_pin=cost_pin, warmup_pin=warmup_pin)


def tests(cmd, dest, paths, core):
    tree = paths['core']/'first/tree'
    build, grid = tree/'build', dest/'visibility'
    exe = build/'replay_rows'
    result = cmd('workspace-tests', *PY, '-m', 'unittest', 'discover', '-s', 'tools', '-p', 'test_workspace.py')
    require(re.search(rb'Ran [1-9][0-9]* tests? in ', offline_review.read(result)), 'no workspace tests')
    cmd('comparison-tests', *PY, '-m', 'unittest', 'discover', '-s', 'tools', '-p', 'test_probe_comparison.py')
    cmd('warmup-tests', *PY, '-m', 'unittest', 'discover', '-s', 'tools', '-p', 'test_warmup.py')
    cmd('warmup-view', 'node', 'website/check_warmup.cjs', paths['measure']/'hardware.json')
    cmd('cost-view', 'node', 'website/check_cost.cjs', paths['measure']/'hardware.json')
    cmd('probe-view', 'node', 'website/check_probes.cjs', paths['measure']/'hardware.json')

    # Keep each dependent sequence ordered. Run only independent checks together,
    # after all native measurement and cooldown work is over.
    def check(name):
        if name == 'matrix':
            cmd('visibility', 'node', 'website/check_visibility.cjs')
            cmd('matrix', 'node', 'website/visibility_matrix.cjs', 'create', grid)
            cmd('matrix-verify', 'node', 'website/visibility_matrix.cjs', 'verify', grid)
            cmd('matrix-native', *PY, 'website/check_visibility.py', build, grid)
        elif name == 'negative':
            cmd('negative', 'node', 'website/check_visibility_matrix.cjs', dest/'challenges')
        elif name == 'warsaw':
            cmd('warsaw', 'node', 'website/check_warsaw.cjs', tree/'warsaw-check')
            cmd('warsaw-regenerate', *PY, 'website/make_warsaw.py', build/'warsaw_quote_replay', dest/'warsaw')
            require(checksum(dest/'warsaw/warsaw-fixture.js') == checksum(ROOT/'website/warsaw-fixture.js'),
                    'Warsaw fixture not reproducible')
        elif name == 'engine':
            cmd('samples', *PY, 'website/check_samples.py', exe)
            cmd('engine', 'node', 'website/check_engine.cjs', build)
            for test in ('window', 'dashboard', 'reliability'):
                cmd(test, 'node', f'website/check_{test}.cjs')
            cmd('bundle-failures', *PY, 'website/check_bundle_failures.py')
            cmd('rivals', 'node', 'website/check_rivals.cjs', build)
            cmd('rivals-oracle', *PY, 'website/check_rivals.py')
            cmd('recovery', *PY, 'website/check_recovery.py')
        else:
            cmd(name, 'node', f'website/check_{name}.cjs')
            cmd(name+'-native', *PY, f'website/check_{name}.py', exe)

    groups = ('matrix','negative','lab','calendar','sensitivity','warsaw','engine','shifts','timing')
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(check, groups))
    return dict(grid=checksum(grid/'manifest.json'))


def product(cmd, dest, paths, core, reference=None):
    source = paths['core']/'source'
    first, second = paths['core']/'first', paths['core']/'second'
    tree = first/'tree'
    run, paper = tree/'wide-run', tree/'paper-check/wide'
    pins = read(run/'verified.json')
    paper_pin = read(paper/'paper.json')['paper_sha256']
    cmd('study', *PY, 'website/evidence.py', 'study', run/'fit', run/'run', dest/'study.json',
        '--freeze-pin', pins['freeze_sha256'], '--evaluation-pin', pins['evaluation_sha256'])
    cmd('portfolio', *PY, 'website/handoff.py', 'portfolio', tree/'build/replay_rows', run/'fit', run/'run',
        paper, source, first, second, dest/'portfolio.json', '--paper-pin', paper_pin,
        '--rerun-pins', *core['reviews'])
    cmd('package-tests', *PY, 'website/check_private_bundle.py', source, paper,
        dest/'study.json', dest/'portfolio.json')
    for name in ('native','hardware'):
        offline_review.save(dest/(name+'.json'), offline_review.read(paths['measure']/(name+'.json')))
    warm_pin = read(paths['measure']/'receipt.json')['details']['warmup_pin']
    companion = ['--reference',reference[0],'--reference-pin',reference[1]] if reference else []
    export = dest/'boundary.json'
    boundary_pin = last_line(cmd('boundary', *PY, 'tools/boundary_review.py', tree/'build',
        paths['measure']/'warmup', export, '--pin', warm_pin, *companion))
    cmd('boundary-view', 'node', 'website/check_boundary.cjs', export)
    cmd('bundle', *PY, 'website/bundle.py', '--output', dest/HTML, '--study', dest/'study.json',
        '--portfolio', dest/'portfolio.json', '--native', dest/'native.json', '--hardware', dest/'hardware.json',
        '--boundary', export)
    for label, name in [('zip',ARCHIVE), ('repeat','repeat.zip')]:
        log = cmd(label, *PY, 'website/private_bundle.py', 'create', dest/name, source, paper,
                  dest/'study.json', dest/'portfolio.json', '--source-pin', core['source'], '--paper-pin', paper_pin)
        require(checksum(dest/name) == last_line(log), 'ZIP write mismatch')
    pin = checksum(dest/ARCHIVE)
    require(pin == checksum(dest/'repeat.zip'), 'package builds differ')
    cmd('verify', *PY, 'website/private_bundle.py', 'verify', dest/ARCHIVE, '--pin', pin)
    with ZipFile(dest/ARCHIVE) as archive:
        require(archive.testzip() is None, 'damaged ZIP')
        offline_review.save(dest/'portable.html', archive.read(HTML))
    return dict(archive=pin, html=checksum(dest/HTML), boundary=boundary_pin,
                reference_pin=reference[1] if reference else None, matching_files=core['comparison']['matching_files'])


def browser(cmd, dest, paths, core):
    folder = paths['product']
    pages = ['website/index.html', folder/HTML, folder/'portable.html']
    for name in ('visibility','shifts','rivals','timing','calendar','warsaw'):
        cmd(name, 'node', f'website/check_{name}_browser.cjs', *pages)
    cmd('playback', 'node', 'website/check_browser.cjs', *pages)
    cmd('dashboard-browser', 'node', 'website/check_dashboard_browser.cjs', *pages[:2])
    cmd('loop-browser', 'node', 'website/check_loop_browser.cjs', *pages[:2])
    cmd('positions-browser', 'node', 'website/check_positions_browser.cjs', *pages[:2])
    cmd('touch-browser', 'node', 'website/check_touch_browser.cjs', *pages[:2])
    cmd('recovery-browser', 'node', 'website/check_import_recovery.cjs', *pages[:2])
    cmd('evidence', 'node', 'website/check_evidence.cjs', folder, folder/HTML)
    cmd('handoff', 'node', 'website/check_handoff.cjs', folder/HTML)
    cmd('portable', 'node', 'website/check_handoff.cjs', folder/'portable.html', '--portable')
    cmd('boundary', 'node', 'website/check_boundary_browser.cjs', folder/HTML, folder/'portable.html')
    return dict(pages=3)


STEPS = dict(measure=measure, tests=tests, product=product, browser=browser)


def chain(folder, pin, *, archived=False):
    """Follow only direct sibling stage names. Verify all ancestry before using any binary."""
    paths, records = {}, {}
    while True:
        kind = folder.name.split('-')[0]
        require(kind in STAGES and re.fullmatch(kind+r'(-[1-9][0-9]*)?', folder.name),
                'invalid stage directory')
        if kind == 'core' and not archived:
            record = verify_core(folder, pin)
        else:
            record = validate(folder, pin, kind)
        paths[kind], records[kind] = folder, record
        if kind == 'core':
            if archived:
                offline_review.verify(folder/'source', record['source'])
                actual = offline_review.compare(folder/'first', folder/'second', record['reviews'])
                require(actual == record['comparison'], 'archived build comparison changed')
                for name in ('first', 'second'):
                    require(read(folder/name/'review.json')['source'] == record['source'], 'wrong source pin')
            break
        if not archived:
            require(record['inputs'] == inputs(kind), 'workspace sources changed since '+kind)
        parent = record['parent']
        expected = STAGES[STAGES.index(kind)-1]
        require(re.fullmatch(expected+r'(-[1-9][0-9]*)?',parent['name']), 'invalid stage order')
        folder, pin = folder.parent/parent['name'], parent['pin']
    return paths, records


def next_folder(root, name):
    out = root/name
    n = 1
    while out.exists() or out.is_symlink():
        n += 1
        out = root/f'{name}-{n}'
    return out


@contextmanager
def exclusive(root):
    require(root.resolve()==root.absolute() and root.stat().st_mode & 0o077 == 0,
            'expected a private, direct workspace directory')
    fd = os.open(root/'.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'invalid workspace lock')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def advance(previous, pin, stop, reference=None):
    paths, records = chain(previous, pin)
    core = records['core']
    expected = core['environment']
    require(preflight(expected['compilers']) == expected, 'changed build environment')
    driver = checksum(Path(__file__))
    start = len(paths)
    require(start <= STAGES.index(stop)+1, 'requested stage precedes completed work')
    remaining = STAGES[start:STAGES.index(stop)+1]
    require(not reference or 'product' in remaining, 'reference requires a fresh product stage')
    for kind in remaining:
        dest = next_folder(previous.parent, kind)
        baseline = inputs(kind)
        runner = Runner(dest)
        try:
            kwargs = {'reference':reference} if reference and kind=='product' else {}
            details = STEPS[kind](runner.command, dest, paths, core, **kwargs)
            require(inputs(kind) == baseline and checksum(Path(__file__)) == driver, 'source changed during '+kind)
            chain(previous, pin)
            pin = seal(dest, dict(kind=kind, parent={'name':previous.name,'pin':pin},
                                  inputs=baseline, driver_sha256=driver, details=details))
        except BaseException as exc:
            offline_review.save(dest/'failure.json', offline_review.encode(
                dict(kind=kind, error=type(exc).__name__, reason=str(exc), resume=previous.name, pin=pin)))
            raise
        paths[kind] = previous = dest
        print(f'{dest} {pin}', flush=True)
    return previous, pin


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='action', required=True)
    for action in ('doctor', 'build', 'resume', 'verify', 'verify-archive'):
        mode = modes.add_parser(action)
        if action != 'doctor':
            mode.add_argument('path', type=Path, help='fresh workspace for build, sealed stage otherwise')
        if action in ('doctor', 'build'):
            mode.add_argument('--compilers', nargs=2, metavar=('FIRST', 'SECOND'))
        if action in ('resume', 'verify', 'verify-archive'):
            mode.add_argument('--pin', required=True, help='previously recorded SHA-256 of stage receipt')
        if action in ('build', 'resume'):
            mode.add_argument('--through', choices=STAGES, default='product')
        if action == 'resume':
            mode.add_argument('--reference',type=Path)
            mode.add_argument('--reference-pin')
    args = parser.parse_args()
    if args.action in ('doctor', 'build'):
        gcc = next((f'g++-{v}' for v in range(18, 11, -1) if shutil.which(f'g++-{v}')), 'g++')
        compilers = args.compilers or ['clang++', gcc]
        if args.action == 'doctor':
            print(json.dumps(preflight(compilers), indent=2))
            return
    folder = args.path.absolute()
    if args.action in ('verify', 'verify-archive'):
        archived = args.action == 'verify-archive'
        _, records = chain(folder, args.pin, archived=archived)
        print(json.dumps(dict(verified=list(reversed(records)), release_authorized=False,
                              checked_against_current_sources=not archived,
                              comparison=records['core']['comparison'],
                              details={k:v['details'] for k,v in records.items() if k != 'core'}), indent=2))
        return
    if args.action == 'build':
        require(folder == folder.resolve(), 'choose a direct workspace path')
        folder.mkdir(mode=0o700)
        with exclusive(folder):
            previous = folder/'core'
            pin = prepare(previous, compilers)
            print(f'{previous} {pin}', flush=True)
            advance(previous, pin, args.through)
    else:
        with exclusive(folder.parent):
            require((args.reference is None)==(args.reference_pin is None),'reference needs path and pin')
            reference = (args.reference.absolute(),args.reference_pin) if args.reference else None
            advance(folder, args.pin, args.through, reference)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f'workspace stopped: {error}')
