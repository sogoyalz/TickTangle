"""Recheck four generated probe launches and compare two native drivers in both orders."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from statistics import median
import sys

from workspace_core import PY, ROOT, Runner, checksum, offline_review, require
sys.path.insert(0, str(ROOT/'pilot'))
import native_repeat

ORDER = ('A1', 'B1', 'B2', 'A2')
MODES = ('0', '16', '1')


def plan_without_driver(report):
    # The matrix executable is the only permitted difference between builds.
    plan = dict(report['plan'])
    binaries = dict(plan.pop('inputs'))
    driver = binaries.pop('native_probe_matrix')
    order = [tuple(t[k] for k in ('pair','position','arm','paced','null','stride'))
             for t in report['trials']]
    return (plan, binaries, order, report['files']['reference.tsv']), driver


def compare(reports):
    require(set(reports) == set(ORDER), 'incomplete launch inventory')
    rows, drivers, streams = [], {}, set()
    for schedule in native_repeat.NAMES:
        reference = None
        for name in ORDER:
            report = reports[name][schedule]
            key, driver = plan_without_driver(report)
            require(reference is None or key == reference, 'changed comparison inputs or trial order')
            reference = key
            require(drivers.setdefault(name[0], driver) == driver, 'changed build within variant')
            stream = report['files']['timings.csv']
            require(stream not in streams, 'duplicate measurement stream')
            streams.add(stream)
        for launch in ('1', '2'):
            old, new = [reports[v+launch][schedule]['gates'] for v in 'AB']
            require(set(old) == set(new) == {'0/0','0/1','1/0','1/1'}, 'incomplete comparison')
            for cell in sorted(old):
                a, b = old[cell], new[cell]
                row = dict(schedule=schedule, order='AB' if launch=='1' else 'BA', cell=cell,
                           original=a, candidate=b, change=None)
                if 'reason' not in a and 'reason' not in b:
                    row['change'] = {k:b['median_capacity'][k]/a['median_capacity'][k]-1 for k in MODES}
                rows.append(row)
    require(drivers['A'] != drivers['B'], 'two different matrix builds required')
    summary = {}
    if all(r['change'] is not None for r in rows):
        for stride in MODES:
            values = [r['change'][stride] for r in rows]
            summary[stride] = dict(minimum=min(values), median=median(values), maximum=max(values),
                                   higher=sum(x > 0 for x in values), comparisons=len(values))
    return dict(schema=1, scope='synthetic_development', transfer_qualified=False,
                drivers=drivers, rows=rows, capacity_summary=summary)


def read_pins(folder, expected):
    path = folder/'attempts.log'
    data = offline_review.read(path)
    require(offline_review.sha(data) == expected, 'unexpected launch record')
    lines = data.decode().splitlines()
    require(len(lines) == 12, 'missing or extra launch records')
    pins = {}
    for index, name in enumerate(ORDER):
        start, *entries = lines[index*3:index*3+3]
        require(start.split()[1:] == ['start',name], 'wrong variant order')
        pins[name] = {}
        for schedule, entry in zip(native_repeat.NAMES, entries):
            pin, filename = entry.split(maxsplit=1)
            require(Path(filename).absolute() == (folder/name/schedule/'report.json').absolute(),
                    'wrong schedule path')
            pins[name][schedule] = pin
    return pins


def launch(folder, builds):
    runner = Runner(folder)
    def identities():
        return {label:{name:checksum(build/name) for name in native_repeat.BINARIES}
                for label,build in builds.items()}
    before = identities()
    require(before['A']['native_probe_matrix'] != before['B']['native_probe_matrix'] and
            all(before['A'][n]==before['B'][n] for n in ('native_clock_probe','replay_rows')),
            'change only the matrix driver')
    offline_review.save(folder/'comparison-plan.json', offline_review.encode(
        dict(order=ORDER, programs=before, scope='synthetic_development', transfer_qualified=False)))
    path = folder/'attempts.log'
    failed = False
    with path.open('x') as ledger:
        for name in ORDER:
            print(datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'start', name,
                  file=ledger, flush=True)
            try:
                runner.command(name, *PY, 'python/analysis/native_experiment.py', builds[name[0]], folder/name)
                for schedule in native_repeat.NAMES:
                    report = folder/name/schedule/'report.json'
                    print(checksum(report), report, file=ledger, flush=True)
            except (OSError, ValueError) as error:
                print('failed',name,str(error),file=ledger,flush=True)
                failed = True
    require(not failed and identities()==before, 'failed launch or changed build, retain all attempts')
    pin = checksum(path)
    print('attempts', pin, flush=True)
    return pin


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('folder','original','candidate','output'):
        parser.add_argument(key, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--pin')
    mode.add_argument('--launch', action='store_true', help='measure into a new private folder before review')
    args = parser.parse_args()
    builds = {'A':args.original,'B':args.candidate}
    if args.launch:
        require(not args.output.exists() and not args.output.is_symlink(), 'fresh report path required')
        args.pin = launch(args.folder, builds)
    pins = read_pins(args.folder, args.pin)
    reports = {}
    for name in ORDER:
        run = native_repeat.read_run(args.folder/name, pins[name], builds[name[0]])
        reports[name] = {k:v[0] for k,v in run.items()}
    result = compare(reports)
    require(pins == read_pins(args.folder,args.pin), 'changed launch record')
    result.update(attempts_sha256=args.pin, reports=pins, analysis_sha256=checksum(Path(__file__)))
    offline_review.save(args.output, offline_review.encode(result))
    print(json.dumps(result['capacity_summary'],indent=2))
    print(checksum(args.output))


if __name__ == '__main__':
    main()
