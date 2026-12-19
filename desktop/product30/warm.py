import sys,time,json,hashlib,csv
import server
sys.path.insert(0,'../product26')
import importlib.util
spec=importlib.util.spec_from_file_location('reference','../product29/server.py')
old=importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
w=csv.writer(sys.stdout)
w.writerow(['day','tickers','reference_ms','parallel_ms','cached_ms','bytes','packed','events','sha256'])
for i,d in enumerate(['12']*4):
 for names,t in [(['AAPL','MSFT','NVDA'],57300),(['TSLA'],40387)]:
  old.cache.clear();server.cache.clear()
  args=dict(day=d,symbols=names,begin=t,length=30)
  result={}
  for mod in ([old,server] if i%2==0 else [server,old]):
   start=time.monotonic()
   data,hit=mod.response('window',args)
   elapsed=round(1000*(time.monotonic()-start),2)
   assert not hit
   if mod==server:
    start=time.monotonic()
    repeat,hit=server.response('window',args)
    cached=round(1000*(time.monotonic()-start),2)
    assert hit and repeat==data
   result[mod]=elapsed, data.rsplit(b',"ms":',1)[0]
  assert result[old][1]==result[server][1]
  w.writerow([d,'+'.join(names),result[old][0],result[server][0],cached,len(data),len(next(reversed(server.cache.values()))),len(json.loads(data)['clip']['ordinals']),hashlib.sha256(result[old][1]).hexdigest()])
  sys.stdout.flush()
