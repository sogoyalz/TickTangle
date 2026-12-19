"""Compare the generated calendar's seven maps and paired totals with native replay."""
from collections import Counter
import base64
from datetime import date
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from check_lab import HERE, TYPES, fit, replay, write_receipt


def check(exe, folder):
    samples = json.loads((HERE/'samples.js').read_text().split(' = ', 1)[1].strip()[:-1])
    raw = {s['id']:base64.b64decode(s['data'], validate=True) for s in samples}
    order = ['pair_train','calm','open','burst','pair_test']
    reports = json.loads(subprocess.check_output(['node',HERE/'check_calendar.cjs','--json']))
    assert len(reports)==4
    for n,report in enumerate(reports,1):
        config = report['prepared']['plan']['lock']['config']
        workers,cost = config['workers'],config['cost']
        training = {}
        for i,name in enumerate(order[:n],1):
            path = folder/(name+'.gz')
            path.write_bytes(gzip.compress(raw[name],mtime=0))
            receipt = folder/(name+'.tsv')
            with receipt.open('wb') as stream:
                write_receipt(exe,path,cost,workers,stream)
            training[date(2000,1,i)] = receipt
        fitted = fit(training,dict.fromkeys(TYPES,cost),workers,1729,100000,34200000000004,
                     include_co_burst=True,smoothing=True)
        assert fitted['peak_headroom_ns_by_worker']==config['headroom']
        assert str(fitted['co_burst']['cpu_objective_ns_squared'])==config['cpuObjective']
        assert {k:dict(v) for k,v in config['maps'].items()}==fitted['maps']
        assert fitted['features']=={f['symbol']:dict(count=f['count'],work_ns=f['work'],peak_ns=f['peak'])
                                    for f in config['features']}
        for control in config['controls']:
            if not control.get('rotated'):
                ref = fit(training,dict.fromkeys(TYPES,cost),workers,1729,control['width'],
                          34200000000004+control['offset'],include_co_burst=True,smoothing=True)
                assert dict(control['owners'])==ref['maps']['co_burst']
                assert int(control['objective'])==ref['co_burst']['objective_ns_squared']
        assert len(report['days'])==len(order)-n
        for name,day in zip(order[n:],report['days']):
            scores = {}
            for method,owners in config['maps'].items():
                key = tuple(map(tuple,owners))
                if key not in scores:
                    scores[key] = replay(exe,raw[name],folder,owners,workers,cost)
                scores[method] = scores[key]
            assert len(day['controls']) == len(config['controls']) == 7
            for control,count in zip(config['controls'],day['controls']):
                owners = control['owners']
                key = tuple(map(tuple,owners))
                if key not in scores:
                    scores[key] = replay(exe,raw[name],folder,owners,workers,cost)
                assert sum(v[1]=='isolation_recoverable' for v in scores[key].values())==count
            for reference in ('hash','cpu'):
                base = scores[reference]
                for method,actual in day[reference].items():
                    experiment = scores[method]
                    assert base.keys()==experiment.keys()
                    transitions = Counter((base[k][1],experiment[k][1]) for k in base)
                    late = 'isolation_recoverable'
                    assert len(base)==actual['eligible']
                    assert transitions['intrinsic','intrinsic']==actual['intrinsic']
                    assert transitions[late,'on_time']==actual['rescues']
                    assert transitions['on_time',late]==actual['harms']
                    assert sum(label==late for _,label in experiment.values())==actual['recoverable']
                    assert sum(x['rescues'] for _,x in actual['changes'])==actual['rescues']
                    assert sum(x['harms'] for _,x in actual['changes'])==actual['harms']
        print(f"{n} training, {len(order)-n} evaluation, {workers} workers, seven maps and both references matched")


if __name__=='__main__':
    if not __debug__:
        raise SystemExit("Enable assertions")
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]),Path(tmp))
