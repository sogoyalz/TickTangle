"""Cross-check the offline placement viewer against the Python and C++ pipelines."""
import base64
from datetime import date
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT/"python/placement"), str(ROOT/"python/analysis")]
from baselines import fit, TYPES
from replay_receipt import write_receipt


def replay(binary, raw, folder, owners, workers, cost):
    path = folder/"owners.tsv"
    path.write_text("".join(f"{name}\t{worker}\n" for name, worker in owners))
    result = subprocess.check_output([binary, str(cost), str(workers), path], input=gzip.compress(raw, mtime=0))
    scores = {}
    for line in result.decode('ascii').splitlines():
        fields = line.split('\t')
        if fields[0] == 'score':
            key = tuple(map(int, fields[1:5]))
            assert key not in scores
            scores[key] = (int(fields[5]), fields[-1])
    return scores


def check(binary, folder):
    samples = json.loads((HERE/'samples.js').read_text().split(' = ', 1)[1].strip()[:-1])
    files = {s['id']: base64.b64decode(s['data'], validate=True) for s in samples}
    training = files['pair_train']
    target = files['pair_test']
    reports = json.loads(subprocess.check_output(['node', HERE/'check_lab.cjs', '--json']))
    assert len(reports) == 4
    path = folder/'train.gz'
    path.write_bytes(gzip.compress(training, mtime=0))
    receipt = folder/'train.tsv'
    for report in reports:
        c = report['lock']['config']
        assert hashlib.sha256(training).hexdigest() == c['source']['stream']
        assert hashlib.sha256(target).hexdigest() == report['source']['stream']
        workers, cost = c['workers'], c['cost']
        with receipt.open('wb') as out:
            write_receipt(binary, path, cost, workers, out)

        def reference(h, offset):
            return fit({date(2000, 1, 1):receipt}, dict.fromkeys(TYPES,cost), workers, 1729,
                       h, 34_200_000_000_004+offset, include_co_burst=True, smoothing=True)

        fit_result = reference(c['h'], c['offset'])
        assert int(c['cpuObjective']) == fit_result['co_burst']['cpu_objective_ns_squared']
        assert c['headroom'] == fit_result['peak_headroom_ns_by_worker']
        assert len(c['maps']) == len(report['results']) == 7
        for f in c['features']:
            assert fit_result['features'][f['symbol']] == dict(count=f['count'], work_ns=f['work'], peak_ns=f['peak'])
        refs = {k: replay(binary, target, folder, c['maps'][k], workers, cost) for k in ['hash','cpu']}
        for method, arm in report['results'].items():
            assert dict(arm['owners']) == dict(c['maps'][method]) == fit_result['maps'][method]
            actual = replay(binary, target, folder, arm['owners'], workers, cost)
            for ref, base in refs.items():
                compared = arm if ref == 'hash' else report['againstCpu'][method]
                assert base.keys() == actual.keys() and len(actual) == compared['eligible']
                assert sum(label == 'intrinsic' for _,label in actual.values()) == compared['intrinsic']
                assert sum(label == 'isolation_recoverable' for _,label in actual.values()) == compared['recoverable']
                changes = {k[1]: ('rescues' if actual[k][1]=='on_time' else 'harms', base[k][0]-actual[k][0])
                           for k in base if base[k][1] != actual[k][1]}
                assert {row['ordinal']:(row['effect'],row['delta']) for row in compared['changed']} == changes
        for control, count in zip(c['controls'], report['controls']):
            if not control.get('rotated'):
                ref = reference(control['width'], control['offset'])
                assert dict(control['owners']) == ref['maps']['co_burst']
                assert int(control['objective']) == ref['co_burst']['objective_ns_squared']
                assert control['discriminated'] == ref['co_burst']['objective_discriminated']
            actual = replay(binary, target, folder, control['owners'], workers, cost)
            assert sum(label == 'isolation_recoverable' for _,label in actual.values()) == count
        print(f"{workers} workers at {cost} ns matched Python features, maps and C++ paired outcomes")


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable assertions')
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'build/release/replay_rows', Path(tmp))
