"""Reconstruct a timeline CSV from a separately pinned, verified timeline payload."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path

from offline_review import read, require, sha

HEADER = ('receipt_sha256,workload,placement,pair,position,prefix_ms,status,cursor_ns,'
          'ordinal,locate,worker,due_ns,attempt_ns,before_publish_ns,start_ns,finish_ns,stage')
STAGES = ('Not due', 'Awaiting dispatch', 'Preparing', 'Handoff', 'In service', 'Finished')


def load(path, pin):
    envelope = json.loads(read(path))
    require(set(envelope) == {'payload', 'sha256'} and
            sha(envelope['payload'].encode()) == pin == envelope['sha256'], 'timeline pin mismatch')
    data = json.loads(envelope['payload'])
    require(data['kind'] == 'boundary' and data['scope'] == 'synthetic_boundary' and
            data['schema'] == 1 and 1 <= len(data['runs']) <= 2, 'unknown timeline')
    return data


def reconstruct(data, case, arm, pair, cursor):
    """Use the selected history suffix in source order, never the UI's paging or filters."""
    require(case in ('aligned','staggered','edge') and arm in (0,1) and 0 <= pair <= 10,
            'invalid selection')
    rows = [HEADER]
    ticks = [0]
    for run in data['runs']:
        group = run['report']['cases'][case]
        ticks.extend([-group['epsilon_ns'], group['epsilon_ns']])
        selected = sorted((t['prefix_ms'], i, t) for i,t in enumerate(group['trials'])
                          if (t['arm'], t['pair']) == (arm, pair))
        require([x[0] for x in selected] == [2,4], 'missing or duplicate length')
        for length, i, trial in selected:
            trace = run['traces'][case][i]
            base = [run['pin'], case, arm, pair, trial['position'], length, trial['status'], cursor]
            if trial['status'] != 'ok':
                require(trace is None, 'unexpected failed-trial clocks')
                rows.append(','.join(map(str, base)) + ','*9)
                continue
            count = 336*length
            history = data['history'][case][-count:]
            require(len(history) == len(trace['clocks']) == count, 'wrong prefix length')
            for (ordinal,loc,due), clocks in zip(history, trace['clocks']):
                owner = (loc-1)%2 if arm else int(loc>2)
                edges = [due, *clocks]
                require(len(edges) == 5 and edges == sorted(edges), 'invalid clock sequence')
                ticks.extend(edges)
                stage = STAGES[bisect_right(edges, cursor)]
                rows.append(','.join(map(str, [*base, ordinal, loc, owner, *edges, stage])))
    require(min(ticks) <= cursor <= max(ticks), 'cursor outside selected histories')
    return ('\n'.join(rows)+'\n').encode()


def verify(data, raw, *selection):
    expected = reconstruct(data, *selection)
    require(raw == expected, 'CSV differs from selected clocks, identities or stages')
    return dict(rows=raw.count(b'\n')-1, csv_sha256=sha(raw))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('timeline', type=Path)
    parser.add_argument('csv', type=Path)
    parser.add_argument('--pin', required=True, help='previously retained timeline payload SHA-256')
    parser.add_argument('--workload', required=True, choices=['aligned','staggered','edge'])
    parser.add_argument('--placement', required=True, choices=['packed','split'])
    parser.add_argument('--pair', required=True, type=int)
    parser.add_argument('--cursor-ns', required=True, type=int)
    args = parser.parse_args()
    print(json.dumps(verify(load(args.timeline, args.pin), read(args.csv), args.workload,
                            int(args.placement == 'split'), args.pair, args.cursor_ns)))
