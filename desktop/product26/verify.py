from indexed import *
import sys,time
def normalized(rows):
 return {s['name']:(s['loc'],s['state'],s['halt'],sorted(s['orders'])) for s in rows}
def accept(clip):
 subprocess.run(['node',root/'check_clip.cjs'],input=json.dumps(clip,separators=(',',':')).encode(),check=True)
def run(d):
 print('Checking',d,flush=True)
 validate(d)
 o=prior/d
 lines=(o/'index.tsv').read_text().splitlines()
 frames=(o/'clips.bin').read_bytes()
 pos=0
 with (o/'books.tsv').open() as f:
  for k,t in enumerate((34260,43200,57300)):
   expected=[int(line.split()[1]) for line in lines if line.startswith(str(k)+' ')]
   then=time.monotonic()
   clip=query(d,['AAPL','MSFT','NVDA'],t*10**9,(t+30)*10**9)
   print('ms',round((time.monotonic()-then)*1000),d,t,flush=True)
   check(clip['ordinals']==expected)
   raw=base64.b64decode(clip['raw'])
   check(frames[pos:pos+len(raw)]==raw)
   pos+=len(raw)
   for edge,key in [('B','initial'),('E','terminal')]:
    for state in clip[key]:
     win,mark,loc,sym,trading,halt,size=f.readline().split()
     check((int(win),mark,int(loc),sym,trading,halt)==(k,edge,state['loc'],state['name'],state['state'],state['halt']))
     orders={}
     for _ in range(int(size)):
      ident,side,n,price=f.readline().split()
      orders[ident]=(side,int(n),int(price))
     check(len(orders)==int(size)==len(state['orders']))
     for ident,side,n,price in state['orders']:check(orders.pop(ident)==(side,n,price))
   del clip
  check(not f.read() and pos==len(frames))
 # Check a fourth symbol at a non-preset start and an entire minute against the earlier scan.
 symbol='TSLA'
 row=next(s for s in (o/'activity.tsv').read_text().splitlines() if s.startswith(symbol+'\t'))
 values=list(map(int,row.split()[1:]))
 m=next(i for i in range(211,390) if 0<values[i]<24000)
 t=34200+60*m
 clip=query(d,[symbol],t*10**9,(t+60)*10**9)
 raw=io.BytesIO(base64.b64decode(clip['raw']))
 jobs=0
 for seq in clip['ordinals']:
  body=raw.read(int.from_bytes(raw.read(2),'big'))
  jobs+=body[:1] in b'AFECXDU'
 check(jobs==values[m] and len(clip['ordinals'])<30000)
 accept(clip)
 print(d,'three raw windows, ordinals, both snapshots and separate TSLA minute verified',flush=True)
def test_more(d):
 start=34260*10**9
 names=['NVDA','MSFT','AAPL']
 a=query(d,names,start,start+60*10**9)
 check(len(a['ordinals'])==30000)
 b=query(d,names,start,start+60*10**9,a['ordinals'][-1])
 check(normalized(a['terminal'])==normalized(b['initial']))
 check(a['ordinals'][-1]<b['ordinals'][0])
 accept(b)
 print('Continuation verified',flush=True)
 for args in [(d,[],start,start+1),(d,['AAPL','AAPL'],start,start+1),(d,['NOTASXYZ'],start,start+1),(d,names,start,start+61*10**9),(d,names,0,start),(d,['ATEST'],start,start+60*10**9),(d,names,start,start+1,1)]:
  try:query(*args)
  except ValueError:pass
  else:raise AssertionError(args)
 print('Invalid and empty requests rejected',flush=True)
 begin,end,buf=arguments(d,['TSLA'],start,start+10**9)
 lines=buf.splitlines()
 first=lines[2].split()
 first[-1]=b'0'*64;lines[2]=b' '.join(first)
 result=subprocess.run([root/'query',root/d/'blocks.bin',str(begin),str(end)],input=b'\n'.join(lines)+b'\n',capture_output=True)
 check(result.returncode==1 and not result.stdout)
 print('Damaged block binding rejected before output',flush=True)
if __name__=='__main__':
 for d in sys.argv[1:]:
  run(d)
  if d=='09':test_more(d)
