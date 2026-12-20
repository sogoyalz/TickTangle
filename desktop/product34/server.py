"""Private loopback workspace. Never serve directories, feeds or arbitrary files."""
from pathlib import Path
import sys
local=Path(__file__).resolve().parent
here=local.parent/'product29'
from indexed import *
import monitor
from fast import query,client
import socket, select, shutil
import zlib
import storage,sqlite3
import http.server,threading,secrets,time,webbrowser,sys
from collections import OrderedDict
from functools import lru_cache
@lru_cache(maxsize=8)
def activity(d):
 o=root/d
 meta=json.loads((o/'manifest.json').read_text())
 check(digest(o/'activity.tsv')==meta['files']['activity.tsv'])
 result={}
 with (o/'activity.tsv').open() as f:
  for line in f:
   name,*fields=line.split()
   values=list(map(int,fields))
   result[name]=(sum(values),values.index(max(values)))
 return result
def process(route,args):
 check(type(args) is dict)
 d=args.get('day')
 check(type(d) is str and d in rows)
 if not (root/d/'catalog.json').exists():raise ValueError('Date has not finished indexing')
 catalog(d)
 if route=='lookup':
  name=args['symbol']
  check(isinstance(name,str) and len(name)<=8)
  counts=activity(d)
  total,peak=counts.get(name,(None,None))
  return dict(matches=[s for s in counts if s.startswith(name)][:12],total=total,peak=peak)
 t=time.monotonic()
 begin,length,names=args['begin'],args['length'],args['symbols']
 check(type(names) is list and type(begin) is int and type(length) is int and 34200<=begin<57600 and 1<=length<=60)
 clip=query(d,names,begin*10**9,min(57600,begin+length)*10**9,args.get('after',0))
 return dict(clip=clip,day=d,symbols=names,ms=round(1000*(time.monotonic()-t)))
# Exact repeats only. Never persist a browser request or its result.
cache=OrderedDict()
cache_lock=threading.Lock()
cap=64*1024*1024
@lru_cache(maxsize=8)
def identity(d):
 return stamps(d)
def stamps(d):
 return tuple((s.st_ino,s.st_size,s.st_ctime_ns) for s in
              ((root/d/f).stat() for f in ('blocks.bin','ranges','catalog.json','manifest.json','activity.tsv')))
generation=0
def performance(args):
 global generation
 if args not in ({"op":"read"},{"op":"clear"}):raise ValueError('Invalid performance request')
 with cache_lock:
  if args['op']=='clear':
   generation+=1
   cache.clear()
  return dict(monitor.snapshot(),pages=len(cache),packed=sum(map(len,cache.values())))
issued=OrderedDict()
def selection(d,names,start,length,after):
 return d,tuple(names),start,length,after

def check_view(v):
 storage.validate(v)
 if v['kind']=='placement':return
 for i,d in enumerate(v['days']):
  names=v['symbols'] if v['kind']=='replay' else [v['symbols'][i]]
  key=selection(d,names,v['start'],v['length'],v['after'])
  check(identity(d)==stamps(d))
  with cache_lock:count=issued.get(key)
  if not count or (v['kind']=='replay' and v['at']>count):
   raise ValueError('Reload this replay before saving its position.')

def response(route,args):
 check(type(args) is dict)
 d=args.get('day')
 check(type(d) is str and d in rows)
 if not (root/d/'catalog.json').exists():raise ValueError('Date has not finished indexing')
 check(identity(d)==stamps(d))
 key=json.dumps(args,sort_keys=True,separators=(',',':'))
 if route!='window':
  data=json.dumps(process(route,args),separators=(',',':')).encode()
  check(identity(d)==stamps(d))
  return data,False
 with cache_lock:
  epoch=generation
  gate=waiting.setdefault(key,[threading.Lock(),0])
  gate[1]+=1
 try:
  with gate[0]:
   check(identity(d)==stamps(d))
   with cache_lock:
    packed=cache.get(key)
    if packed is not None:cache.move_to_end(key)
   if packed is not None:return zlib.decompress(packed),True
   result=process(route,args)
   data=json.dumps(result,separators=(',',':')).encode()
   if len(data)>cap:raise ValueError('Book exceeds the viewer limit')
   packed=zlib.compress(data,1)
   check(identity(d)==stamps(d))
   with cache_lock:
    if 'clip' in result:
     view=selection(d,args['symbols'],args['begin'],args['length'],args.get('after',0))
     issued[view]=len(result['clip']['ordinals'])
     issued.move_to_end(view)
     while len(issued)>256:issued.popitem(last=False)
    if epoch!=generation:return data,False
    cache[key]=packed
    while sum(map(len,cache.values()))>16*1024*1024 or len(cache)>12:cache.popitem(last=False)
   return data,False
 finally:
  with cache_lock:
   gate[1]-=1
   if not gate[1]:del waiting[key]
waiting={}
slots={key:threading.BoundedSemaphore(2) for key in ("lookup","window","workspace","performance")}
class Handler(http.server.BaseHTTPRequestHandler):
 def setup(self):
  super().setup()
  self.connection.settimeout(30)
 def log_message(self,*a):pass
 def send(self,code,data,kind='application/json',cached=False):
  streaming=hasattr(data,'fileno')
  size=os.fstat(data.fileno()).st_size if streaming else len(data)
  self.send_response(code)
  if cached:self.send_header("X-Replay-Cache","hit")
  for k,v in [('Content-Type',kind+'; charset=utf-8'),('Content-Length',str(size)),('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),('Referrer-Policy','no-referrer'),('X-Frame-Options','DENY'),('Cross-Origin-Resource-Policy','same-origin'),('Content-Security-Policy',"frame-ancestors 'none'")]:
   self.send_header(k,v)
  self.end_headers()
  try:
   if streaming:shutil.copyfileobj(data,self.wfile,128*1024)
   else:self.wfile.write(data)
  except (BrokenPipeError,ConnectionResetError):pass
 def route(self):
  if self.headers.get_all('Host')!=[self.server.host]:return None
  path=self.path.partition('?')[0]
  return path[len(self.server.prefix):] if path.startswith(self.server.prefix) else None
 def do_GET(self):
  key=self.route()
  if key not in self.server.pages:return self.send(404,b'{}')
  with self.server.pages[key].open('rb') as page:self.send(200,page,'text/html')
 def do_POST(self):
  key=self.route()
  if key not in ('lookup','window','workspace','performance') or self.headers.get('Origin')!='http://'+self.server.host:return self.send(403,b'{}')
  if len(self.headers.get_all('Content-Length',[]))!=1 or len(self.headers.get_all('Origin',[]))!=1:return self.send(400,b'{}')
  if self.headers.get('Content-Type')!='application/json' or self.headers.get('Transfer-Encoding'):return self.send(400,b'{}')
  try:
   length=int(self.headers.get('Content-Length','0'))
   check(0<length<=2048)
   args=json.loads(self.rfile.read(length))
  except Exception:return self.send(400,b'{}')
  if not slots[key].acquire(timeout=10):return self.send(429,b'{"error":"Please wait for the previous request to finish"}')
  try:
   if key=='performance':return self.send(200,json.dumps(performance(args)).encode())
   if key=='workspace':
    if isinstance(args,dict) and args.get('op') in ('save','record'):check_view(args['value'])
    try:self.send(200,json.dumps(storage.run(self.server.db,args)).encode())
    except sqlite3.Error:self.send(500,b'{"error":"Local storage unavailable"}')
    return
   client.disconnected=lambda: bool(select.select([self.connection],[],[],0)[0]) and not self.connection.recv(1,socket.MSG_PEEK)
   data,cached=monitor.measure(response,args) if key=='window' else response(key,args)
   self.send(200,data,cached=cached)
  except (KeyError,TypeError,ValueError) as e:
   message=str(e) if type(e)==ValueError else 'Invalid selection'
   self.send(400,json.dumps(dict(error=message)).encode())
  except ConnectionError:return
  except Exception:self.send(500,b'{"error":"Cannot verify this window. Check the local index"}')
  finally:
   client.disconnected=None
   slots[key].release()
class BoundedServer(http.server.ThreadingHTTPServer):
 request_queue_size=32
 handlers=threading.BoundedSemaphore(12)
 def process_request(self,request,address):
  if not self.handlers.acquire(False):
   self.shutdown_request(request)
   return
  try:super().process_request(request,address)
  except BaseException:
   self.handlers.release()
   raise
 def process_request_thread(self,request,address):
  try:super().process_request_thread(request,address)
  finally:self.handlers.release()

def make():
 server=BoundedServer(('127.0.0.1',0),Handler)
 server.host='127.0.0.1:'+str(server.server_port)
 server.prefix='/'+secrets.token_hex(24)+'/'
 server.db=(local if '--test' in sys.argv else here)/(f'test-{os.getppid()}.sqlite' if '--test' in sys.argv else 'workspace.sqlite')
 server.pages={s:local/s for s in ('index.html','replay.html')}
 server.pages.update({name:local/name for name in ('compare.html','placement.html','home.html')})
 server.pages['home.html']=local/'home.html'
 for d in rows:
  name=f'day-{d}.html'
  server.pages[name]=local/name
 server.url='http://'+server.host+server.prefix
 return server
if __name__=='__main__':
 with make() as server:
  if '--test' in sys.argv:
   print(server.url,flush=True)
  else:
   check((root/'pins.json').exists())
   print('TickTangle is available only on this Mac. Press Control-C to stop.')
   print(server.url+'home.html',flush=True)
   webbrowser.open(server.url+'home.html')
  try:server.serve_forever()
  except KeyboardInterrupt:pass
