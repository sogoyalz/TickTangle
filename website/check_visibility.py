"""Independent offline group scan over native depth snapshots and job clocks."""
from collections import Counter, defaultdict
import csv
import hashlib
import base64
import gzip
from itertools import groupby
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'tests/integration'))
from check_archive_oracle import history


def observations(build, wire):
    lines = subprocess.check_output([build/'order_book_trace', '--prefix'], input=wire).decode().splitlines()
    assert lines.pop().startswith('end ')
    depth = {}
    for line in lines:
        record, bids, asks = line.split('|')
        def top(side):
            return tuple(map(int, side.split()[0].split(':'))) if side.strip() else (None, None)
        bid, bq = top(bids)
        ask, aq = top(asks)
        depth[int(record.split()[0])] = (bid, ask, bq, aq)
    # Reconstruct each valid episode independently in wire order.
    events = defaultdict(list)
    active, trading, halted = False, set(), set()
    offset = ordinal = 0
    while offset < len(wire):
        length = int.from_bytes(wire[offset:offset+2], 'big')
        msg = wire[offset+2:offset+2+length]
        offset += length+2
        ordinal += 1
        loc = int.from_bytes(msg[1:3], 'big')
        t = int.from_bytes(msg[5:11], 'big')
        typ = chr(msg[0])
        if typ == 'S':
            if msg[11:] == b'Q':
                active = True
            elif msg[11:] == b'M':
                active = False
                for entries in events.values():
                    entries.append((t, ordinal, 'nontrading'))
        elif typ == 'H' or (typ == 'h' and msg[19:20] == b'Q'):
            before = loc in trading and loc not in halted
            if typ == 'H':
                (trading.add if msg[19:20] == b'T' else trading.discard)(loc)
            else:
                (halted.add if msg[20:] == b'H' else halted.discard)(loc)
            if active and before and (loc not in trading or loc in halted):
                events[loc].append((t, ordinal, 'nontrading'))
        elif typ == 'Q':
            events[loc].append((t, ordinal, 'auction'))
        elif ordinal in depth and active and loc in trading and loc not in halted:
            state = depth[ordinal]
            bid, ask = state[:2]
            if bid is None or ask is None:
                state = 'missing_side'
            elif not bid or not ask:
                state = 'zero_price'
            elif bid >= ask:
                state = 'locked_or_crossed'
            events[loc].append((t, ordinal, state))
    return events


def episodes(entries):
    batch = []
    for t, ordinal, value in entries:
        if isinstance(value, tuple):
            batch.append((t, ordinal, value))
        else:
            yield [x for x in batch if x[0] != t], value
            batch = []
    assert not batch


def scan(events, clocks):
    expected = {}
    for loc, entries in events.items():
        for episode, reason in episodes(entries):
            snapshots = [list(block) for _, block in groupby(episode, lambda row: row[0])]
            for key in ('price', 'stable', 'size'):
                changed = []
                limit = 4 if key == 'size' else 2
                for prev, group in zip(snapshots, snapshots[1:]):
                    t, last, state = group[-1]
                    if prev[-1][2][:limit] == state[:limit]:
                        continue
                    barrier = last
                    if key == 'stable':
                        # Walk backward, stopping on the first departure from the final price.
                        for _, job, point in reversed(group):
                            if point[:2] != state[:2]:
                                break
                            barrier = job
                    changed.append((t, last, barrier, state))
                for j, (t, last, barrier, state) in enumerate(changed):
                    end, own = clocks[barrier]
                    slot = dict(arrival=t, barrier=barrier, shared=end-t, isolated=own-t)
                    if j+1 < len(changed):
                        deadline, _, successor, _ = changed[j+1]
                        label = 'on_time' if end < deadline else 'intrinsic' if own >= deadline else 'isolation_recoverable'
                        slot.update(next=successor, lifetime=deadline-t, outcome=label)
                    else:
                        slot.update(reason=reason, lifetime=None, outcome='censored')
                    expected[last, key] = (slot, state)
    return expected


def native(build, wire, events, cost, workers):
    lines = subprocess.check_output([build/'replay_rows', str(cost), str(workers)],
                                    input=gzip.compress(wire, mtime=0)).decode().splitlines()
    clocks = {}
    primary = {}
    for line in lines:
        fields = line.split('\t')
        if fields[0] == 'job':
            clocks[int(fields[1])] = int(fields[7]), int(fields[9])
        elif fields[0] == 'version':
            primary[int(fields[2])] = fields[6], fields[8]
    expected = scan(events, clocks)
    assert primary == {i: (str(v.get('next', '-')), v.get('reason', '-'))
                       for (i, k), (v, _) in expected.items() if k == 'price'}
    return expected


def check(build, case, result):
    wire = base64.b64decode(case.get('wire') or result['wire'], validate=True)
    expected = native(build, wire, observations(build, wire), case['cost'], case['workers'])
    actual = {}
    for group in result['groups']:
        state = tuple(group[k] for k in ('bid','ask','bidQty','askQty'))
        for key in ('price', 'stable', 'size'):
            if key in group:
                assert (group['last'], key) not in actual
                actual[group['last'], key] = group[key], state
    assert actual.keys() == expected.keys(), (case.get('id'), actual.keys() ^ expected.keys())
    for k, v in expected.items():
        assert actual[k] == v, (k, actual[k], v)
    return len(expected)


def check_matrix(build, folder, examples):
    manifest = json.loads((folder/'manifest.json').read_bytes())
    assert manifest['scope'] == 'synthetic' and len(manifest['runs']) == 140
    by_key = {(r['id'], r['workers'], r['cost']): r for r in manifest['runs']}
    expected = {}
    changes = {}
    for name, encoded in examples.items():
        wire = base64.b64decode(encoded, validate=True)
        events = observations(build, wire)
        for workers in (1, 2, 4, 8):
            for cost in (50, 300, 500, 1000, 2000):
                assert by_key[name, workers, cost]['stream'] == hashlib.sha256(wire).hexdigest()
                slots = native(build, wire, events, cost, workers)
                outcomes = {key: v['outcome'] for key, (v, _) in slots.items()}
                for rule in ('price', 'stable', 'size'):
                    key = (name, str(workers), str(cost), rule)
                    labels = {i: label for (i, k), label in outcomes.items() if k == rule}
                    totals = Counter(labels.values())
                    n = len(labels) - totals['censored']
                    missed = totals['isolation_recoverable']
                    expected[key] = (n, totals['censored'], totals['on_time'], totals['intrinsic'], missed,
                                     10000 * missed / n if n else None)
                    if rule != 'price':
                        counts = Counter((outcomes.get((i, 'price'), 'absent'), label)
                                         for i, label in labels.items())
                        changes.update({key + pair: count for pair, count in counts.items()})
    with (folder/'summary.csv').open(newline='') as stream:
        rows = csv.reader(stream)
        next(rows)
        for row in rows:
            assert len(row) == 10
            assert expected.pop(tuple(row[:4])) == (*map(int, row[4:9]), float(row[9]) if row[9] else None)
    with (folder/'transitions.csv').open(newline='') as stream:
        rows = csv.reader(stream)
        next(rows)
        for row in rows:
            assert len(row) == 7 and changes.pop(tuple(row[:6])) == int(row[6])
    assert not expected and not changes
    print('All 140 settings, 420 CSV summaries and every transition matched native clocks and offline scans')


def main(build, folder=None):
    ids = ['ties','f16','open','calm','burst','pair_train','pair_test']
    cases = [dict(id=name, workers=2, cost=1000 if name in ids[:2] else 300) for name in ids]
    for seed in range(100):
        s, _ = history(seed)
        cases.append(dict(wire=base64.b64encode(b''.join(s.frames)).decode(),
                          workers=[1,2,4,8][seed%4], cost=[1,7,12][seed%3]))
    rows = subprocess.check_output(['node', HERE/'check_visibility.cjs','--oracle'],
                                   input=json.dumps(cases).encode()).splitlines()
    assert len(rows) == len(cases)
    total = sum(check(build, case, json.loads(row)) for case, row in zip(cases, rows))
    if folder:
        examples = {name: json.loads(row)['wire'] for name, row in zip(ids, rows)}
        check_matrix(build, folder, examples)
    print(len(rows), 'sessions and', total, 'rule-specific versions matched native books, clocks and independent group scans')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Assertions required')
    main(*map(Path, sys.argv[1:]))
