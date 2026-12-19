"""Small independent oracle. Enumerate every add-back order and every omission."""
from itertools import permutations, combinations
from pathlib import Path
from random import Random
import json
import math
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'pilot'))
from queue_scoring import Job, fifo_completions


def check(spec, actual):
    jobs = [Job(*row) for row in spec['jobs']]
    target = jobs[-1].symbol
    rivals = sorted({j.symbol for j in jobs} - {target})
    owners = dict.fromkeys([target, *rivals], 0)
    finishes = {}
    for k in range(len(rivals)+1):
        for group in combinations(rivals, k):
            retained = [j for j in jobs if j.symbol == target or j.symbol in group]
            finishes[frozenset(group)] = list(fifo_completions(retained, owners))[-1].shared_finish
    full, own = finishes[frozenset(rivals)], finishes[frozenset()]
    assert (actual['full'], actual['own'], actual['rivals']) == (full, own, rivals)
    assert len(actual['groups']) == len(finishes)
    deadline = spec['deadline']
    assert actual['classification'] == ('On time' if full < deadline else 'Intrinsic' if own >= deadline else 'Recoverable')
    for mask, g in enumerate(actual['groups']):
        removed = {r for i, r in enumerate(rivals) if mask & (1 << i)}
        retained = frozenset(rivals)-removed
        value = finishes[retained]
        rescue = value < deadline <= full
        minimal = rescue and not any(t > retained and v < deadline for t, v in finishes.items())
        assert g == dict(mask=mask, finish=value, advance=full-value, rescued=rescue, minimal=minimal)
    sums = dict.fromkeys(rivals, 0)
    for order in permutations(rivals):
        for k, symbol in enumerate(order):
            change = finishes[frozenset(order[:k+1])]-finishes[frozenset(order[:k])]
            sums[symbol] += change
            for name, sequence in [('forward', rivals), ('reverse', rivals[::-1])]:
                if list(order) == sequence:
                    assert actual['contributions'][rivals.index(symbol)][name] == change
    assert int(actual['permutations']) == math.factorial(len(rivals))
    assert {row['symbol']: int(row['numerator']) for row in actual['contributions']} == sums


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable assertions')
    rng = Random(1729)
    examples = []
    for i in range(300):
        jobs, t = [], 0
        symbols = 'ABCDEF'[:1+i%6]
        for _ in range(rng.randint(0, 20)):
            t += rng.choice([0, 0, 1, 2, 10])
            jobs.append([rng.choice(symbols), t, rng.randint(1, 8)])
        jobs.append(['A', t+rng.randrange(3), rng.randint(1, 8)])
        examples.append(dict(unit='ns', jobs=jobs, deadline=jobs[-1][1]+rng.randint(1, 32)))
    results = json.loads(subprocess.check_output(['node', HERE/'check_rivals.cjs', '--oracle'],
                                                 input=json.dumps(examples).encode()))
    assert len(results) == len(examples)
    for spec, result in zip(examples, results):
        check(spec, result)
    print(len(results), 'cases,', sum(len(r['groups']) for r in results), 'subsets and',
          sum(int(r['permutations']) for r in results), 'orders matched the Python FIFO oracle.')
