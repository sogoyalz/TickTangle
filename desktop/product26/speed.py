from server import response
from time import monotonic
from indexed import rows,check
import csv,sys,json
w=csv.writer(sys.stdout)
w.writerow(['day','symbols','start_seconds_et','interval_seconds','messages','response_bytes','first_ms','repeat_ms'])
for d in rows:
 for names,t in [(['TSLA'],40387),(['AAPL','MSFT','NVDA'],57300)]:
  args=dict(day=d,symbols=names,begin=t,length=30)
  start=monotonic()
  data,cached=response('window',args)
  cold=monotonic()
  repeat,hit=response('window',args)
  hot=monotonic()
  check(not cached and hit and data==repeat)
  w.writerow([d,'+'.join(names),t,30,len(json.loads(data)['clip']['ordinals']),len(data),round((cold-start)*1000,2),round((hot-cold)*1000,3)])
  sys.stdout.flush()
