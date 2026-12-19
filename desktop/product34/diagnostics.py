import server as s,monitor as m,threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
read=lambda:s.performance({'op':'read'})
clear=lambda:s.performance({'op':'clear'})
args=dict(day='08',symbols=['AAPL'],begin=34260,length=30)
started=threading.Event()
ready=threading.Event()
def slow(*_):
 started.set()
 assert ready.wait(5)
 return {'ok':True}
with patch.object(s,'process',side_effect=slow),ThreadPoolExecutor(1) as pool:
 f=pool.submit(m.measure,s.response,args)
 assert started.wait(5) and read()['active']==1
 clear()
 ready.set()
 assert f.result()[1]==False and read()['pages']==0
 assert not m.measure(s.response,args)[1]
 for _ in range(110):assert m.measure(s.response,args)[1]
 assert len(m.samples['hit'])==100 and read()['hit']==110 and read()['miss']==2
 assert read()['pages']==1
 for bad in [None,{},dict(op='clear',extra=True),dict(op='write')]:
  try:s.performance(bad)
  except ValueError:pass
  else:raise AssertionError()
 assert read()['pages']==1
 assert clear()['packed']==0
try:m.measure(s.response,{'day':'bad'})
except ValueError:pass
else:raise AssertionError()
assert read()['failed']==1 and read()['active']==0
assert 'AAPL' not in str(read())
print('Clear during reconstruction, cache reuse, bounded samples, invalid operations and failure accounting passed')
