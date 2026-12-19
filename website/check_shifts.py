"""Recompute the viewer controls using NumPy, Python placement and native scores."""
import base64
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from check_lab import HERE, TYPES, replay, write_receipt
from baselines import collect_training, pack
from co_burst import place_co_burst


def rotate(demand, rng):
    width = 3_000_000
    result = {}
    for symbol, bins in sorted(demand.items()):
        result[symbol] = {}
        groups = defaultdict(dict)
        for (day, bucket), work in bins.items():
            block, offset = divmod(bucket, width)
            groups[day, block][offset] = work
        for (day, block), group in sorted(groups.items()):
            draw = int(rng.random_raw())
            while draw >= (1 << 64) // width * width:
                draw = int(rng.random_raw())
            for offset, work in group.items():
                key = day, block * width + (offset + draw) % width
                assert key not in result[symbol]
                result[symbol][key] = work
        assert Counter(result[symbol].values()) == Counter(bins.values())
    return result


def check(exe, folder, option):
    samples = json.loads((HERE/'samples.js').read_text().split(' = ', 1)[1].strip()[:-1])
    raw = {s['id']: base64.b64decode(s['data'], validate=True) for s in samples}
    report = json.loads(subprocess.check_output(['node', HERE/'check_shifts.cjs', option]))
    config = report['lock']['config']
    workers, cost = config['workers'], config['cost']
    training = {}
    for i, name in enumerate(['pair_train', 'calm'], 1):
        path = folder/(name+'.gz')
        path.write_bytes(gzip.compress(raw[name], mtime=0))
        receipt = folder/(name+'.tsv')
        with receipt.open('wb') as stream:
            write_receipt(exe, path, cost, workers, stream)
        training[date(2000, 1, i)] = receipt
    features, demand, _ = collect_training(training, dict.fromkeys(TYPES, cost), 100000,
                                           34200000000004, include_co_burst=True)
    assert dict(config['cpu']) == pack(features, workers, 'work_ns')
    rng = np.random.PCG64(1729)
    assert len(config['rows']) == 100
    for i, row in enumerate(config['rows']):
        bins = rotate(demand, rng) if i else demand
        owners, objective, discriminated = place_co_burst(bins, workers, 100000)
        assert owners == dict(config['maps'][row['map']])
        collisions = Counter(key for b in bins.values() for key in b)
        assert row['sharedBuckets'] == sum(n > 1 for n in collisions.values())
        assert (row['trial'], int(row['objective']), row['discriminated']) == (i, objective, discriminated)

    daily = []
    gains = [Fraction() for _ in config['maps']]
    assert len(report['days']) == 3
    for day, name in zip(report['days'], ['open', 'burst', 'pair_test']):
        daily.append([])
        base = replay(exe, raw[name], folder, config['cpu'], workers, cost)
        late = 'isolation_recoverable'
        assert day['eligible'] == len(base)
        assert day['cpu'] == sum(v[1] == late for v in base.values())
        for i, owners in enumerate(config['maps']):
            scores = replay(exe, raw[name], folder, owners, workers, cost)
            assert base.keys() == scores.keys()
            transitions = Counter((base[k][1], scores[k][1]) for k in base)
            rescues, harms = transitions[late, 'on_time'], transitions['on_time', late]
            assert day['intrinsic'] == transitions['intrinsic', 'intrinsic']
            assert day['results'][i] == dict(recoverable=sum(v[1] == late for v in scores.values()),
                                             rescues=rescues, harms=harms, net=rescues-harms)
            daily[-1].append(Fraction(10000 * (rescues-harms), len(base)))
            gains[i] += daily[-1][-1] / len(report['days'])
    summary = report['summary']
    aligned = gains[0]
    controls = sorted(gains[r['map']] for r in config['rows'][1:])
    assert summary['p95'] == float(controls[94])
    assert summary['aligned'] == float(aligned)
    assert summary['above'] == (aligned > controls[94])
    assert summary['ties'] == controls.count(aligned)
    assert summary['gains'] == [float(gains[r['map']]) for r in config['rows']]
    assert len(summary['omissions']) == 3
    for i, omit in enumerate(summary['omissions']):
        remaining = [(a+b)/2 for a, b in zip(daily[i-1], daily[i-2])]
        cut = sorted(remaining[r['map']] for r in config['rows'][1:])[94]
        assert omit == dict(date=report['days'][i]['date'], aligned=float(remaining[0]),
                            p95=float(cut), above=remaining[0] > cut)
    print(cost, 'ns, 100 training fits,', len(gains), 'maps, native daily scores and exact gains matched')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable assertions')
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        for option in ['--json', '--stress']:
            check(Path(sys.argv[1]), Path(tmp), option)
