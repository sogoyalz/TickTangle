"""Build the private warm-up timeline from one or two pinned synthetic runs."""
import argparse
from bisect import bisect_right
import json
import os
from pathlib import Path

from workspace_core import offline_review as io, require
import warmup

STAGES = ('future', 'dispatch', 'producer', 'handoff', 'service', 'finished')


def counts(rows, cursor):
    """Times are due, attempt, before-publish, service start, service finish."""
    totals = [0]*len(STAGES)
    for row in rows:
        require(len(row) == 5 and all(a <= b for a,b in zip(row,row[1:])), 'reversed job clocks')
        totals[bisect_right(row, cursor)] += 1
    return totals


def check_worker(rows, measured, epsilon):
    require(len(rows) == measured['jobs'] and rows, 'missing worker jobs')
    require(all(a[-1] <= b[-2] for a,b in zip(rows,rows[1:])), 'worker overlap')
    at = counts(rows, 0)
    require(at[0] == 0 and at[1] == measured['unissued'] and
            rows[-1][-1] == -measured['margin_ns'] and
            [len(rows)-counts(rows,t)[-1] for t in (epsilon,0,-epsilon)] == measured['unfinished'],
            'worker totals disagree with original boundary')
    return at


def project(raw, group, jobs):
    lines = iter(raw.splitlines())
    result = []
    for t in group['trials']:
        require(next(lines,b'').startswith(b'prefix,'), 'missing prefix')
        header = next(lines,b'').split(b',')
        require(len(header)==18 and header[0]==b'trial' and header[7].decode()==t['status'],
                'unexpected trial')
        n = t['prefix_ms']*336
        origin = warmup.native.BEGIN-t['prefix_ms']*1000000
        require(int(header[15])==n and int(header[16])==origin, 'wrong measurement edge')
        trace = []
        workers = [[],[]]
        for index in range(int(header[14])):
            raw_row = next(lines, b'')
            require(raw_row.startswith(b'probe,'), 'missing probe')
            if index >= n or t['status'] != 'ok':
                continue
            fields = raw_row.split(b',')
            ordinal,loc,due = jobs[index+1344-n]
            owner = warmup.native.OWNERS[t['arm']][loc-1]
            require(list(map(int,fields[1:5])) == [index,ordinal,owner,due-origin],
                    'job differs from shared history')
            stamps = [int(v)+origin-warmup.native.BEGIN for v in fields[5:]]
            trace.append(stamps)
            workers[owner].append([due-warmup.native.BEGIN,*stamps])
        if t['status']!='ok':
            result.append(None)
            continue
        at = [check_worker(rows, summary, group['epsilon_ns'])
              for rows,summary in zip(workers,t['workers'])]
        result.append(dict(clocks=trace, at=at))
    require(next(lines,None) is None, 'extra timing input')
    return result


def source(build, folder, pin, histories):
    report = warmup.verify(build,folder,pin)
    receipt = io.read(folder/'receipt.json')
    require(io.sha(receipt)==pin, 'warm-up receipt changed')
    files = json.loads(receipt)['files']
    streams, traces = {}, {}
    for name in warmup.CASES:
        key = 'logs/'+name+'.log'
        raw = io.read(folder/key)
        streams[name] = io.sha(raw)
        require(streams[name]==files[key], 'timing file changed after verification')
        traces[name] = project(raw,report['cases'][name],histories[name])
    return dict(pin=pin,streams=streams,report=report,traces=traces)


def distinct(runs):
    seen = set()
    for run in runs:
        for digest in run['streams'].values():
            require(digest not in seen, 'duplicate timing stream')
            seen.add(digest)


def render(build, folder, pin, reference=None):
    histories = {}
    for name in warmup.CASES:
        _,jobs = warmup.fixture(name)
        prefix = [j for j in jobs if 4000000<=j[2]<warmup.native.BEGIN]
        require(len(prefix)==1344, 'wrong warm-up inventory')
        histories[name] = prefix
    runs = [source(build,folder,pin,histories)]
    if reference:
        path, other = reference
        require(other!=pin and path!=folder, 'duplicate warm-up receipt')
        runs.append(source(build,path,other,histories))
    distinct(runs)
    history = {case:[[ordinal,loc,t-warmup.native.BEGIN] for ordinal,loc,t in jobs]
               for case,jobs in histories.items()}
    data = dict(schema=1,kind='boundary',scope='synthetic_boundary',release_authorized=False,
                transfer_qualified=False, history=history, runs=runs,
                binary=warmup.plan(build)['inputs']['native_probe_matrix'])
    payload = json.dumps(data, sort_keys=True, separators=(',',':'), allow_nan=False)
    require(len(payload)<24*1024*1024, 'timeline exceeds viewer limit')
    return io.encode(dict(payload=payload, sha256=io.sha(payload.encode())))


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('build','folder','output'):
        parser.add_argument(arg,type=Path)
    parser.add_argument('--pin',required=True)
    parser.add_argument('--reference',type=Path)
    parser.add_argument('--reference-pin')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    require((args.reference is None)==(args.reference_pin is None), 'reference needs directory and pin')
    ref = (args.reference.absolute(),args.reference_pin) if args.reference else None
    raw = render(args.build.absolute(),args.folder.absolute(),args.pin,ref)
    if args.check:
        require(io.read(args.output)==raw,'boundary export changed')
    else:
        io.save(args.output,raw)
    print(json.loads(raw)['sha256'])
