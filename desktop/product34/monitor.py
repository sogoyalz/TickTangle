import resource,sys,time,threading
from collections import deque
from statistics import median
lock=threading.Lock()
samples={k:deque(maxlen=100) for k in ('hit','miss')}
stats=dict(active=0,failed=0,hit=0,miss=0)
def measure(fn,args):
 with lock:stats['active']+=1
 start=time.monotonic()
 try:
  data,cached=fn('window',args)
 except BaseException:
  with lock:stats['failed']+=1
  raise
 else:
  kind='hit' if cached else 'miss'
  with lock:
   stats[kind]+=1
   samples[kind].append((time.monotonic()-start)*1000)
  return data,cached
 finally:
  with lock:stats['active']-=1
def snapshot():
 def peak(which):
  return round(resource.getrusage(which).ru_maxrss/(1048576 if sys.platform=='darwin' else 1024),1)
 with lock:
  return dict(stats,server=peak(resource.RUSAGE_SELF),reader=peak(resource.RUSAGE_CHILDREN),
    medians={k:round(median(v),2) if v else None for k,v in samples.items()})
