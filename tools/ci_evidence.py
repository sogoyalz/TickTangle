"""Validate local synthetic CI evidence without executing recorded command lines."""
import itertools
import json
import math
import re

import check_boundary_csv
import offline_review as io
import workspace
from workspace_core import checksum, require


def tests_passed(raw):
    matches = re.findall(rb'^Ran ([1-9][0-9]*) tests? in [^\n]+\n\nOK$', raw, re.M)
    require(len(matches) == 1 and raw.rstrip().endswith(b'\nOK'), 'missing or incomplete Python suite')
    return int(matches[0])


def ctest_results(config, log):
    """Match every named CTest registration to exactly one passing log row."""
    names = re.findall(r'^add_test\("([^"]+)"', config, re.M)
    rows = re.findall(r'^\s*(\d+)/(\d+) Test\s+#(\d+): (\S+) \.+\s+Passed\s+[\d.]+ sec\s*$',
                      log, re.M)
    total = len(names)
    require(total and len(set(names)) == total and len(rows) == total,
            'empty, incomplete or duplicate CTest inventory')
    require([int(i) for i,_,_,_ in rows] == list(range(1,total+1)) and
            sorted(int(k) for _,_,k,_ in rows) == list(range(1,total+1)) and
            all(int(n) == total and names[int(k)-1] == name for _,n,k,name in rows),
            'CTest identities changed')
    require(re.findall(r'^100% tests passed(?:, 0 tests failed)? out of (\d+)$',log,re.M)
            == [str(total)], 'missing CTest pass summary')
    return names


def build_results(core):
    results = []
    for name in ('first','second'):
        root = core/name
        family = re.findall(r'^-- The CXX compiler identification is ([\w.+-]+) ([\w.+-]+)$',
                            io.read(root/'configure.log').decode(), re.M)
        require(len(family) == 1, 'unidentified C++ compiler')
        suites = {suite:tests_passed(io.read(root/(suite+'.log'))) for suite in ('tools','pilot','oracle')}
        cases = ctest_results(io.read(root/'tree/build/CTestTestfile.cmake').decode(),
                              io.read(root/'ctest.log').decode())
        results.append(dict(compiler=family[0][0], version=family[0][1], suites=suites, ctest=cases))
    first,second = results
    require(first['compiler'].replace('AppleClang','Clang') != second['compiler'].replace('AppleClang','Clang'),
            'two different compiler families required')
    require(first['suites'] == second['suites'] and first['ctest'] == second['ctest'],
            'mismatched test inventory across builds')
    return results


def completed(logs, commands):
    """Reject missing, extra, failed, partially written or substituted steps."""
    require({p.name for p in logs.iterdir()} == {name+ext for name in commands for ext in ('.log','.jsonl')},
            'incomplete step inventory')
    for name,argv in commands.items():
        raw = io.read(logs/(name+'.jsonl'))
        require(raw.endswith(b'\n') and len(raw.splitlines()) == 2, 'unfinished command '+name)
        start,end = map(json.loads, raw.splitlines())
        require(start == dict(command=list(map(str,argv)),step=name,overrides={}) and
                end == dict(status='complete',exit=0,sha256=checksum(logs/(name+'.log'))),
                'inconsistent command '+name)
    return sorted(commands)


def browser_results(paths):
    expected = {}
    def collect(name,*args):
        require(name not in expected,'duplicate browser step')
        expected[name] = args
    workspace.browser(collect, paths['browser'], paths, None)
    return completed(paths['browser']/'logs', expected)


def timeline_results(data, raw):
    """Recreate all selections in Python independently of the JavaScript viewer."""
    lines = iter(raw.splitlines())
    total = count = 0
    for n in range(1,len(data['runs'])+1):
        sample = dict(data,runs=data['runs'][:n])
        for args in itertools.product(('aligned','staggered','edge'), range(2), range(11), (-1,0,1)):
            csv = check_boundary_csv.reconstruct(sample,*args)
            rows = csv.count(b'\n')-1
            require(json.loads(next(lines,b'null')) == [n,*args,rows,io.sha(csv)],
                    'missing or different timeline CSV '+str((n,*args)))
            total += rows
            count += 1
    require(count and next(lines,None) is None, 'unexpected timeline exports')
    return dict(exports=count,rows=total)


def failures(gate):
    if 'reason' in gate:
        require(gate['reason']=='incomplete trial','unknown failure reason')
        return [gate['reason']]
    lag = gate['worst_lag_ns']
    changes = gate['change_vs_off']
    require(gate['lag_budget_ns']==25000 and type(lag) is int and lag >= 0 and
            set(changes)=={'1','16'} and all(type(x) in (int,float) and math.isfinite(x)
                                            for x in changes.values()), 'invalid timing data')
    reasons = ['producer lag'] if lag >= 25000 else []
    for stride,mode in [('16','sampled'),('1','full')]:
        if abs(changes[stride]) > .05:
            reasons.append(mode+' overhead')
    return reasons


def hardware_results(review):
    keys = set(itertools.product(('aligned','staggered'),('baseline','repeat'),range(2),range(2)))
    failed = 0
    require(review['scope']=='synthetic_repeat' and review['transfer_qualified'] is False,
            'unexpected hardware scope')
    for row in review['rows']:
        key = tuple(row[k] for k in ('schedule','launch','arm','null'))
        require(key in keys and failures(row['gate'])==row['reasons'] and
                row['gate']['qualified'] is (not row['reasons']),
                'duplicate or inconsistent hardware cell')
        keys.remove(key)
        failed += int(bool(row['reasons']))
    require(not keys,'incomplete hardware matrix')
    return dict(cells=len(review['rows']), failed=failed, transfer_qualified=False)
