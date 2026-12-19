from indexed import *
def query(d,symbols,begin,end,after=0):
 check(type(after) is int and 0<=after<=int(rows[d]["frames"]))
 start,stop,request=arguments(d,symbols,begin,end)
 p=subprocess.run([Path(__file__).resolve().parent/'query',root/d/'blocks.bin',str(start),str(stop),str(after)],input=request,capture_output=True,timeout=90)
 if p.returncode==3:raise ValueError('No displayed order updates in this interval. Try the busiest minute or another symbol.')
 check(p.returncode==0)
 payload=p.stdout
 if after:
  stamp,_,payload=payload.partition(b'\n')
  check(start<=int(stamp)<stop)
  start=int(stamp)
 clip=decode(payload,symbols,start,stop)
 check(clip['ordinals'][0]>after)
 return clip
