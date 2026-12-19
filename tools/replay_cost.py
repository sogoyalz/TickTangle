"""Run or recheck the private, generated replay cost matrix. All clocks are in ns."""
import argparse
from itertools import product
import json
import os
from pathlib import Path
import platform
import random
from statistics import median

from workspace_core import Runner, checksum, require, offline_review, seal, validate

SIZES = (65536, 524288)
STRIDES = (0, 16, 1)
SETTINGS = tuple(product(SIZES, STRIDES, (0, 1)))
PHASES = ('setup_ns', 'lead_ns', 'run_and_join_ns', 'collect_ns', 'audit_ns')
BUFFERS = ('lookup_bytes', 'index_bytes', 'worker_bytes', 'output_bytes')
METRICS = (*PHASES, 'wall_ns', 'drain_ns', 'peak_bytes', *BUFFERS)
BLOCKS = 5


def order(paired):
    rng = random.Random(1729)
    for block in range(BLOCKS + 1):
        cases = list(SETTINGS)
        rng.shuffle(cases)
        for case in cases:
            variants = ['current']
            if paired:
                variants.insert(0, 'baseline')
                if (block + SETTINGS.index(case)) % 2:
                    variants.reverse()
            for variant in variants:
                yield [block, *case, variant]


def plan(builds):
    programs = {key: checksum(path/'replay_profile') for key,path in builds.items()}
    require(len(set(programs.values())) == len(programs), 'duplicate executables')
    return dict(schema=1, scope='synthetic_unpaced', transfer_qualified=False,
                platform=platform.platform(), driver=checksum(Path(__file__)), programs=programs,
                sequence=list(order('baseline' in builds)))


def check(row, case):
    _, jobs, stride, null, _ = case
    require(set(row) == {'jobs','stride','null','probes',*METRICS} and all(
        (name=='peak_bytes' and value is None) or (type(value) is int and 0<=value<2**53)
        for name,value in row.items()), 'invalid profile schema')
    # Each group of 31 jobs has ordinals 32k+1 through 32k+31.
    probes = {0:0, 1:jobs, 16:jobs//31 + int(jobs%31>=16)}[stride]
    require([row[k] for k in ('jobs','stride','null','probes')] == [jobs,stride,null,probes],
            'profile from different workload')
    require(row['lead_ns']==1000000 and 0 < row['drain_ns'] <= row['run_and_join_ns']
            and sum(row[name] for name in PHASES) <= row['wall_ns'], 'invalid clock partition')
    require((row['peak_bytes'] is None or row['peak_bytes'] > 0)
            and bool(row['output_bytes']) == bool(row['worker_bytes']) == bool(stride)
            and bool(row['lookup_bytes']) == bool(row['index_bytes']) == (stride == 16),
            'invalid allocation census')
    return row


def unique(pairs):
    obj = dict(pairs)
    require(len(obj)==len(pairs), 'duplicate profile field')
    return obj


def collect(folder, identity, builds):
    logs = folder/'logs'
    expected = {f'trial-{n:03d}.{ext}' for n in range(len(identity['sequence'])) for ext in ('log','jsonl')}
    require({p.name for p in logs.iterdir()}==expected, 'unexpected trial inventory')
    records = []
    for index, case in enumerate(identity['sequence']):
        name = f'trial-{index:03d}'
        log = folder/'logs'/(name+'.log')
        entries = offline_review.read(log.with_suffix('.jsonl')).splitlines()
        require(len(entries)==2,'incomplete trial')
        start, end = (json.loads(line, object_pairs_hook=unique) for line in entries)
        program = str(builds[case[-1]]/'replay_profile')
        require(start==dict(step=name, command=[program,*map(str,case[1:4])], overrides={}) and
                end==dict(status='complete',exit=0,sha256=checksum(log)) and type(end['exit']) is int,
                'failed or altered trial')
        row = check(json.loads(offline_review.read(log),object_pairs_hook=unique),case)
        records.append(dict(block=case[0],variant=case[-1],**row))
    summary = []
    for jobs,stride,null in SETTINGS:
        for variant in sorted(identity['programs']):
            rows = [r for r in records if r['block'] and r['variant']==variant and
                    (r['jobs'],r['stride'],r['null'])==(jobs,stride,null)]
            require(len(rows)==BLOCKS and all(len({r[k] for r in rows})==1 for k in BUFFERS),
                    'inconsistent repetition or buffer count')
            values = {k:median(r[k] for r in rows) if all(r[k] is not None for r in rows) else None
                      for k in METRICS}
            summary.append(dict(jobs=jobs,stride=stride,null=null,variant=variant,**values))
    return dict(schema=1,scope=identity['scope'],transfer_qualified=False,programs=identity['programs'],
                trials=records, medians=summary)


def run(folder, builds):
    identity = plan(builds)
    runner = Runner(folder)
    offline_review.save(folder/'plan.json',offline_review.encode(identity))
    failures = []
    for index, (_,jobs,stride,null,variant) in enumerate(identity['sequence']):
        try:
            runner.command(f'trial-{index:03d}',builds[variant]/'replay_profile',jobs,stride,null)
        except (ValueError,OSError) as e:
            failures.append(str(e))
    if failures:
        offline_review.save(folder/'failures.json',offline_review.encode(failures))
        raise ValueError('incomplete profile, all attempts retained')
    require(plan(builds)==identity, 'executables changed')
    report = collect(folder,identity,builds)
    offline_review.save(folder/'report.json',offline_review.encode(report))
    return seal(folder,dict(kind='replay-cost', plan=checksum(folder/'plan.json'),
                            report=checksum(folder/'report.json')))


def verify(folder, builds, pin, recorded_driver=None):
    record = validate(folder,pin,'replay-cost')
    identity = plan(builds)
    if recorded_driver is not None:
        # Hash the archived script as data. Never execute it.
        identity['driver'] = checksum(recorded_driver)
    require(record['plan']==checksum(folder/'plan.json') and
            offline_review.read(folder/'plan.json')==offline_review.encode(identity),'changed plan')
    require(record['report']==checksum(folder/'report.json') and
            offline_review.read(folder/'report.json')==offline_review.encode(collect(folder,identity,builds)),
            'profile differs from trial logs')


if __name__ == '__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build',type=Path)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--verify-pin')
    parser.add_argument('--recorded-driver',type=Path)
    args=parser.parse_args()
    builds={'current':args.build.absolute()}
    if args.baseline:
        builds['baseline']=args.baseline.absolute()
    if args.verify_pin is not None:
        verify(args.folder.absolute(),builds,args.verify_pin,args.recorded_driver)
        print('Verified all replay profiles')
    else:
        require(args.recorded_driver is None,'archived drivers are for verification only')
        print(run(args.folder.absolute(),builds))
