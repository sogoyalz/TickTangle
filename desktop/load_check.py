"""Bounded loopback exercise for an installed private viewer. No workspace writes."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'build/product34-1.0.5'))
import server

def request(route, payload=None, expected=200, origin=True):
    conn=http.client.HTTPConnection(service.host,timeout=90)
    headers={'Content-Type':'application/json'}
    if origin:headers['Origin']='http://'+service.host
    try:
        conn.request('GET' if payload is None else 'POST',service.prefix+route,
                     None if payload is None else json.dumps(payload),headers)
        response=conn.getresponse()
        if response.status!=expected:raise RuntimeError((route,response.status))
        h=hashlib.sha256()
        while True:
            block=response.read(131072)
            if not block:break
            h.update(block)
        if response.length!=0:raise RuntimeError('Truncated reply')
        return h.digest()
    finally:
        conn.close()

if __name__=='__main__':
    sys.argv.append('--test')
    with server.make() as service:
        worker=threading.Thread(target=service.serve_forever,daemon=True)
        worker.start()
        try:
            request('workspace.sqlite',expected=404)
            request('performance',{'op':'clear'},403,False)
            request('workspace',{'op':'save','name':'bad','value':{}},400)
            request('window',{'day':'08','symbols':['AAPL'],'begin':34260,'length':30,'after':999999999},400)
            payload={'day':'08','symbols':['AAPL','MSFT','NVDA'],'begin':34260,'length':5}
            start=time.monotonic()
            with ThreadPoolExecutor(6) as pool:
                for name in ('home.html','index.html','replay.html'):
                    expected=server.digest(service.pages[name])
                    if any(d.hex()!=expected for d in pool.map(request,[name]*6)):
                        raise RuntimeError('Page mismatch')
                reply=request('window',payload)
                for batch in range(10):
                    if any(d!=reply for d in pool.map(lambda _:request('window',payload),range(24))):
                        raise RuntimeError('Inconsistent cached reply')
            m=server.performance({'op':'read'})
            if (m['active'] or m['failed']!=1 or m['hit']!=240 or m['miss']!=1 or
                m['packed']>16*1024**2 or server.waiting):raise RuntimeError(m)
            print(json.dumps({'seconds':round(time.monotonic()-start,2),'metrics':m}))
        finally:
            service.shutdown()
            worker.join()
