import server as s, indexed, fast, threading, subprocess
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import sys;sys.path.append("../product26")
from verify import normalized,accept
a=dict(day='08',symbols=['NVDA','AAPL'],begin=34260,length=30)
started=threading.Event()
release=threading.Event()
def pause(*args):
 started.set()
 assert release.wait(10)
 return fast.query(*args)
with patch.object(s,'query',side_effect=pause) as spy,ThreadPoolExecutor(2) as workers:
 f=workers.submit(s.response,'window',a)
 assert started.wait(10)
 g=workers.submit(s.response,'window',a)
 release.set()
 data,hit=f.result()
 assert not hit and g.result()==(data,True) and spy.call_count==1 and not s.waiting
with patch.object(s,'stamps',return_value=()):
 try:s.response('window',a)
 except ValueError:pass
 else:raise AssertionError()
for change in [dict(after=True),dict(symbols=['AAPL','AAPL']),dict(after=-1),dict(length=61)]:
 try:s.response('window',{**a,**change})
 except ValueError:pass
 else:raise AssertionError()
assert not s.waiting
print('Concurrent requests, changed identity, invalid arguments and cleanup passed',flush=True)
start,stop,request=indexed.arguments('08',a['symbols'],34260*10**9,34290*10**9)
lines=request.splitlines()
lines[2]=lines[2][:-64]+b'0'*64
p=subprocess.run(['./query',indexed.root/'08'/'blocks.bin',str(start),str(stop)],input=b'\n'.join(lines)+b'\n',capture_output=True)
assert p.returncode==1 and not p.stdout
print('Corrupt block pin rejected',flush=True)
from fast import *
import io
import sys;sys.path.append("../product26")
from verify import normalized
d='09'
symbol='NVDA'
counts=next(list(map(int,s.split()[1:])) for s in (prior/d/'activity.tsv').read_text().splitlines() if s.startswith(symbol+'\t'))
m=next(i for i,n in enumerate(counts) if n>60000)
start=(34200+60*m)*10**9
after=jobs=pages=messages=0
book=None
while True:
 clip=query(d,[symbol],start,start+60*10**9,after)
 assert clip==indexed.query(d,[symbol],start,start+60*10**9,after);accept(clip)
 if book is not None:check(normalized(book)==normalized(clip['initial']))
 book=clip['terminal']
 stream=io.BytesIO(base64.b64decode(clip['raw']))
 for seq in clip['ordinals']:
  check(seq>after);after=seq
  msg=stream.read(int.from_bytes(stream.read(2),'big'))
  jobs+=msg[:1] in b'AFECXDU'
  messages+=1
 pages+=1
 if len(clip['ordinals'])<30000:break
check(jobs==counts[m] and pages>=3)
print(d,symbol,'minute',m,'all',pages,'pages joined',messages,'messages',jobs,'displayed updates verified')
