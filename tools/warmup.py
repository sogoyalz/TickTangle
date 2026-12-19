"""Check two physical prefix lengths with generated books and a fixed measurement edge."""
import argparse
import gzip
import json
import os
from pathlib import Path
import sys

from workspace_core import ROOT, Runner, checksum, offline_review as io, require, seal, validate

sys.path.insert(0, str(ROOT/'python/analysis'))
import native_experiment as native

CASES = ('aligned', 'staggered', 'edge')
PAIRS = 10
CAPACITY = 8192
COST = 300
MAX_INT = (1 << 53) - 1


def fixture(case):
    """Independently walk the generated wire to recover job identities and release times."""
    require(case in CASES, 'unknown schedule')
    raw = bytearray(gzip.decompress(native.fixture(case == 'staggered')))
    offset = ordinal = 0
    jobs = []
    while offset < len(raw):
        start = offset + 2
        offset = start + int.from_bytes(raw[offset:start], 'big')
        ordinal += 1
        require(start + 11 <= offset <= len(raw), 'bad generated frame')
        if raw[start] not in b'AD':
            continue
        loc = int.from_bytes(raw[start+1:start+3], 'big')
        stamp = slice(start+5, start+11)
        t = int.from_bytes(raw[stamp], 'big')
        if case == 'edge' and t == native.BEGIN-native.BURST:
            # Positive control: release the final 84 warm-up jobs 1 ns before the edge.
            t = native.BEGIN-1
            raw[stamp] = t.to_bytes(6, 'big')
        if t < native.END:
            jobs.append((ordinal, loc, t))
    require(len(jobs) == 8 + 95*84, 'unexpected generated workload')
    return gzip.compress(bytes(raw), mtime=0), jobs


def order():
    sequence = native.order_for(PAIRS)
    for pair in range(PAIRS+1):
        first = int(sequence[pair-1]) if pair else 0
        for lane in (0, 1):
            arm = lane ^ (pair % 2)
            for position in (0, 1):
                yield pair, arm, position, first ^ arm ^ position


def model(jobs, arm):
    ready = [0, 0]
    for _, loc, t in jobs:
        if t >= native.BEGIN:
            break
        worker = native.OWNERS[arm][loc-1]
        ready[worker] = max(t, ready[worker]) + COST
    return [max(0, finish-native.BEGIN) for finish in ready]


def boundary(history, edge, epsilon):
    # Inputs are (attempt, finish) in one worker's FIFO order. Include overdue
    # jobs still on the producer. This is not a measurement of ring occupancy.
    require(history, 'empty worker prefix')
    margin = edge - history[-1][1]
    return dict(jobs=len(history), margin_ns=margin,
                unfinished=[sum(end > edge+delta for _,end in history)
                            for delta in (epsilon, 0, -epsilon)],
                unissued=sum(attempt > edge for attempt,_ in history))


def number(s):
    require(s.isascii() and s.isdecimal() and len(s) <= 16 and
            str(int(s)) == s and int(s) <= MAX_INT, 'bad unsigned clock or counter')
    return int(s)


def line(stream, tag, width):
    raw = next(stream, '')
    fields = raw[:-1].split(',')
    require(raw.endswith('\n') and len(fields) == width and fields[0] == tag,
            'missing or malformed '+tag)
    return fields


def analyze(stream, jobs, epsilon):
    summaries = []
    windows = [[j for j in jobs if j[2] >= start] for start in (6000000, 4000000)]
    for pair, arm, position, length in order():
        selected = windows[length]
        prefix = line(stream, 'prefix', 6)
        full, short = model(jobs, arm), model(selected, arm)
        require(full == short and list(map(number, prefix[1:])) ==
                [length, full[0], short[0], full[1], short[1]], 'modeled carry mismatch')
        header = line(stream, 'trial', 18)
        require(header[1:7] == list(map(str, [pair, position, arm, 1, 0, 1])),
                'changed pair, order or mode')
        counts = list(map(number, header[8:17]))
        matched, planned, attempted, published, completed, elapsed, probes, warm, origin = counts
        require(planned == len(selected) and probes == attempted <= planned and
                matched in (0,1), 'wrong measurement inventory')
        if header[-1]:
            require(number(header[-1]) < planned, 'failure outside workload')
        status = header[7]
        require(status in ('ok', 'ring_full', 'worker_error', 'invalid_timestamp',
                           'state_mismatch', 'missing_completion', 'incomplete', 'timestamp_capacity'),
                'unknown prefix status')
        require(origin == selected[0][2] and warm == len(selected)-5376 and
                0 <= completed <= published <= attempted <= planned, 'invalid origin or counts')
        if status == 'ok':
            require(matched and completed == planned and elapsed and not header[-1], 'false success')
        if status == 'ring_full':
            require(published == completed == attempted-1 and header[-1] == str(published),
                    'undrained rejected attempt')
        histories = [[], []]
        ready = [0, 0]
        last = 0
        for i in range(probes):
            row = line(stream, 'probe', 9)
            idx, ordinal, worker, due, attempt, publish = map(number, row[1:7])
            key, loc, t = selected[i]
            require((idx, ordinal, worker, due) == (i, key, native.OWNERS[arm][loc-1], t-origin),
                    'changed job, worker or clock')
            require(max(last, due) <= attempt <= publish, 'producer clock regression')
            last = publish
            if i >= published:
                require(not any(row[7:]), 'unpublished completion')
            elif status in ('ok', 'ring_full', 'state_mismatch'):
                start, finish = map(number, row[7:])
                require(max(publish, ready[worker]) <= start <= finish <= elapsed, 'invalid worker clock')
                ready[worker] = finish
                if i < warm:
                    histories[worker].append((attempt, finish))
            else:
                for field in row[7:]:
                    if field:
                        number(field)
        result = dict(pair=pair, arm=arm, position=position, prefix_ms=2+2*length,
                      status=status, planned=planned, published=published,
                      completed=completed, failed_index=int(header[-1]) if header[-1] else None,
                      modeled_ns=full, workers=None)
        if status == 'ok':
            result['workers'] = [boundary(h, native.BEGIN-origin, epsilon) for h in histories]
        summaries.append(result)
    require(next(stream, None) is None, 'extra prefix records')
    return summaries


def plan(build):
    return dict(schema=1, scope='synthetic_prefix', pairs=PAIRS, capacity=CAPACITY,
                order=native.order_for(PAIRS), cost_ns=COST, edge_ns=native.BEGIN,
                end_ns=native.END, owners=native.OWNERS, release_authorized=False,
                inputs={p.name: checksum(p) for p in (build/'native_probe_matrix',
                        build/'native_clock_probe', Path(native.__file__), Path(__file__))},
                fixtures={case: io.sha(fixture(case)[0]) for case in CASES})


def commands(build, root):
    for case in CASES:
        yield case+'-clock', [build/'native_clock_probe']
        yield case, [build/'native_probe_matrix', root/(case+'.gz'), PAIRS,
                     CAPACITY, native.order_for(PAIRS), '--prefix']


def clock(path):
    fields = [s.split('\t') for s in io.read(path).decode().splitlines()]
    require(len(fields) == len(native.CLOCK_KEYS) and all(len(r)==2 for r in fields) and
            {k for k,_ in fields} == native.CLOCK_KEYS, 'bad clock inventory')
    c = {k:number(v) for k,v in fields}
    require(c['samples']==4096 and c['min_positive_step_ns'] > 0 and
            c['p99_read_pair_ns'] >= c['median_read_pair_ns'] and
            not c['backward_reads'] and not c['cross_thread_violations'], 'clock check failed')
    return max(c['min_positive_step_ns'], c['p99_read_pair_ns'])


def collect(build, root, identity):
    require(io.read(root/'plan.json') == io.encode(identity), 'prefix plan changed')
    logs = root/'logs'
    expected = set()
    results = {}
    for name, args in commands(build, root):
        log = logs/(name+'.log')
        ledger = log.with_suffix('.jsonl')
        expected.update((log, ledger))
        entries = [json.loads(s) for s in io.read(ledger).splitlines()]
        require(io.encode(entries) == io.encode([
            dict(step=name, command=list(map(str,args)), overrides={}),
            dict(status='complete',exit=0,sha256=checksum(log))]), 'failed or altered prefix attempt')
        if name in CASES:
            raw, jobs = fixture(name)
            require(io.read(root/(name+'.gz')) == raw, 'changed synthetic input')
            epsilon = clock(logs/(name+'-clock.log'))
            with log.open(encoding='ascii', newline='') as stream:
                trials = analyze(stream, jobs, epsilon)
            results[name] = dict(epsilon_ns=epsilon, trials=trials)
    require(set(logs.iterdir()) == expected, 'unexpected prefix logs')
    return dict(schema=1, scope='synthetic_prefix', transfer_qualified=False,
                order=identity['order'], cases=results)


def run(build, root):
    identity = plan(build)
    runner = Runner(root)
    io.save(root/'plan.json', io.encode(identity))
    for case in CASES:
        io.save(root/(case+'.gz'), fixture(case)[0])
    failures = []
    for name, args in commands(build, root):
        try:
            runner.command(name, *args)
        except (ValueError, OSError) as err:
            failures.append(str(err))
    if failures:
        io.save(root/'failures.json',io.encode(failures))
        raise ValueError('failed prefix launches retained')
    report = collect(build, root, identity)
    require(plan(build)==identity, 'prefix inputs changed')
    io.save(root/'report.json', io.encode(report))
    return seal(root, dict(kind='warmup'))


def verify(build, root, pin):
    validate(root, pin, 'warmup')
    report = collect(build, root, plan(build))
    require(io.read(root/'report.json') == io.encode(report), 'prefix report changed')
    validate(root, pin, 'warmup')
    return report


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('root', type=Path)
    parser.add_argument('--verify-pin')
    args = parser.parse_args()
    paths = args.build.absolute(), args.root.absolute()
    if args.verify_pin:
        verify(*paths, args.verify_pin)
        print('Reconstructed all prefix comparisons')
    else:
        print(run(*paths))
