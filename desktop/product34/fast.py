from indexed import *
import selectors, threading, time, tempfile
client=threading.local()

def read_native(command, request, limit=64*1024*1024, seconds=90):
 deadline=time.monotonic()+seconds
 with tempfile.TemporaryFile() as source, selectors.DefaultSelector() as poll:
  source.write(request)
  source.seek(0)
  with subprocess.Popen(command,stdin=source,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
   try:
    poll.register(proc.stdout,selectors.EVENT_READ)
    result=bytearray()
    while True:
     if getattr(client,'disconnected',lambda:False)():
      raise ConnectionAbortedError()
     if time.monotonic()>=deadline:raise TimeoutError()
     if not poll.select(.1):continue
     block=os.read(proc.stdout.fileno(),65536)
     if not block:break
     if len(result)+len(block)>limit:raise ValueError('Window too large. Select fewer instruments.')
     result.extend(block)
    return proc.wait(timeout=max(0,deadline-time.monotonic())),bytes(result)
   finally:
    if proc.poll() is None:proc.kill()

def query(d,symbols,begin,end,after=0):
 check(type(after) is int and 0<=after<=int(rows[d]["frames"]))
 start,stop,request=arguments(d,symbols,begin,end)
 code,payload=read_native([Path(__file__).resolve().parent/'query',root/d/'blocks.bin',str(start),str(stop),str(after)],request)
 if code==3:raise ValueError('No displayed order updates in this interval. Try the busiest minute or another symbol.')
 check(code==0)
 if after:
  stamp,_,payload=payload.partition(b'\n')
  check(start<=int(stamp)<stop)
  start=int(stamp)
 clip=decode(payload,symbols,start,stop)
 check(clip['ordinals'][0]>after)
 return clip
