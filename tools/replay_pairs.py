"""Describe matched changes in a verified two-build synthetic replay profile."""
import argparse
import json
import os
from pathlib import Path
from statistics import median

import offline_review as io
import replay_cost as cost


def describe(pairs):
    # Keep block order even if some platforms cannot report peak RSS.
    deltas = [None if a is None or b is None else b - a for a, b in pairs]
    result = dict(deltas=deltas, available=sum(d is not None for d in deltas),
                  minimum=None, median=None, maximum=None, decreased=None, increased=None)
    if result['available'] == cost.BLOCKS:
        result.update(minimum=min(deltas), median=median(deltas), maximum=max(deltas),
                      decreased=sum(d < 0 for d in deltas), increased=sum(d > 0 for d in deltas))
    return result


def metrics(row):
    return {**{k: row[k] for k in cost.METRICS},
            'buffer_bytes': sum(row[k] for k in cost.BUFFERS),
            'post_drain_ns': row['run_and_join_ns'] - row['drain_ns'],
            'other_ns': row['wall_ns'] - sum(row[k] for k in cost.PHASES)}


def compare(trials):
    sequence = list(cost.order(True))
    io.require(len(trials) == len(sequence), 'expected a complete paired run')
    groups = {setting: [] for setting in cost.SETTINGS}
    for offset in range(0, len(sequence), 2):
        pair = trials[offset:offset + 2]
        for row, case in zip(pair, sequence[offset:offset + 2]):
            identity = [row[k] for k in ('block', 'jobs', 'stride', 'null', 'variant')]
            io.require(identity == case and type(row['block']) is int, 'wrong block, case or order')
            cost.check({k:v for k,v in row.items() if k not in ('block', 'variant')}, case)
        block, jobs, stride, null, first = sequence[offset]
        if block:
            groups[jobs, stride, null].append((first, {r['variant']: metrics(r) for r in pair}))
    output = []
    for (jobs, stride, null), group in groups.items():
        io.require(len(group) == cost.BLOCKS, 'incomplete measured pairs')
        changes = {k: describe([(p['baseline'][k], p['current'][k]) for _, p in group])
                   for k in group[0][1]['baseline']}
        output.append(dict(jobs=jobs, stride=stride, null=null,
                           first=[v for v, _ in group], changes=changes))
    return output


def render(folder, builds, pin, driver=None):
    cost.verify(folder, builds, pin, driver)
    # Bind the exact bytes being analysed, even if a file changed after verification.
    receipt = io.read(folder/'receipt.json')
    report = io.read(folder/'report.json')
    io.require(io.sha(receipt) == pin and io.sha(report) == json.loads(receipt)['report'],
               'changed profile after verification')
    data = json.loads(report)
    return io.encode(dict(schema=1, scope='synthetic_unpaced', release_authorized=False,
                          transfer_qualified=False, profile_pin=pin, programs=data['programs'],
                          direction='current minus baseline', measured_blocks=cost.BLOCKS,
                          warmup_included=False, settings=compare(data['trials'])))


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('profile', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--pin', required=True)
    parser.add_argument('--recorded-driver', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    builds = dict(current=args.build.absolute(), baseline=args.baseline.absolute())
    raw = render(args.profile.absolute(), builds, args.pin, args.recorded_driver)
    if args.check:
        io.require(io.read(args.output) == raw, 'paired summary differs from verified measurements')
    else:
        io.save(args.output, raw)
    print(io.sha(raw))
