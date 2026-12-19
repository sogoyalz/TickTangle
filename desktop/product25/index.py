from common import *
import gzip,base64,re,array
def encode(data):
 return base64.b64encode(data).decode('ascii')
def build():
 instruments={}
 dates={}
 for d,row in rows.items():
  o=validate(d)
  market=[]
  checks={}
  for line in (o/'minutes.tsv').read_text().splitlines():
   i,total,s,j,*_=line.split()
   if len(market)==int(i):market.append(int(total))
   assert int(total)==market[int(i)]
   checks.setdefault(s,[]).append(int(j))
  assert len(market)==390 and set(checks)=={'AAPL','MSFT','NVDA'}
  ranking=[]
  tally=[0]*390
  count=0
  with (o/'activity.tsv').open() as f:
   for line in f:
    name,*fields=line.rstrip('\n').split('\t')
    assert re.fullmatch(r'[A-Z0-9][A-Z0-9.=^ +/$#*-]{0,7}',name),repr(name)
    values=list(map(int,fields))
    assert len(values)==390 and min(values)>=0 and max(values)<2**32
    if name in checks:assert values==checks.pop(name)
    ranking.append((name,sum(values)))
    tally=[a+b for a,b in zip(tally,values)]
    buf=array.array('I',values)
    assert buf.itemsize==4
    if sys.byteorder!='little':buf.byteswap()
    record=instruments.setdefault(name,{})
    assert d not in record
    record[d]=buf.tobytes()
    count+=1
  assert count==int(row['symbols']) and market==tally and not checks,(d,count)
  dates[d]=dict(count=count,market=market,leaders=sorted(ranking,key=lambda item:(-item[1],item[0]))[:10])
  assert (root/f'day-{d}.html').is_file()
  print('Reconciled',d,count,sum(market),flush=True)
 empty=bytes(390*4)
 lookup={}
 for name,rec in sorted(instruments.items()):
  lookup[name]=[list(rec),encode(gzip.compress(b''.join(rec.get(d,empty) for d in dates),compresslevel=3,mtime=0))]
 data=json.dumps(dict(dates=dates,lookup=lookup),separators=(',',':'))
 js='const archive='+data+';\n'+(site/'engine.js').read_text()+'\n'+(root/'explorer.js').read_text()
 assert '</script' not in js.lower()
 html=(root/'explorer.html').read_text().replace('SCRIPT_HASH',encode(hashlib.sha256(js.encode()).digest())).replace('SCRIPT_BODY',js)
 publish(root/'index.html',html)
 print('Directory',len(lookup),'instruments',len(html),'bytes')
if __name__=='__main__':build()
