from common import *
import base64,gzip,subprocess
d=sys.argv[1]
o=validate(d)
symbols=['AAPL','MSFT','NVDA']
day=dict(date=rows[d]['date'],dates=list(rows),market=[],series={s:[] for s in symbols},clips=[])
for line in (o/'minutes.tsv').read_text().splitlines():
    i,tot,s,*rest=line.split()
    assert int(i)==len(day['series'][s]) and len(rest)==7
    if int(i)==len(day['market']):day['market'].append(int(tot))
    assert int(tot)==day['market'][int(i)]
    vals=list(map(int,rest))
    jobs,prints,volume,a,h,l,c=vals
    assert min(vals)>=0 and jobs<=int(tot) and (l<=min(a,c)<=max(a,c)<=h if prints else not any(vals[2:]))
    day['series'][s].append(vals)
assert len(day['market'])==390 and all(len(r)==390 for r in day['series'].values())
assert all(sum(day['series'][s][i][0] for s in symbols)<=n for i,n in enumerate(day['market']))
records=[[],[],[]];prev=0
with (o/'clips.bin').open('rb') as raw:
    for row in (o/'index.tsv').read_text().splitlines():
        k,x,n=map(int,row.split())
        buf=raw.read(n+2)
        assert 0<=k<3 and prev<x<=int(rows[d]['frames']) and n==len(buf)-2==int.from_bytes(buf[:2],'big')
        records[k].append((x,buf));prev=x
    assert not raw.read(1)
def snapshot(f,k,edge):
    stocks=[]
    for sym in symbols:
        w,e,l,name,state,halt,count=f.readline().split()
        assert (int(w),e,name)==(k,edge,sym) and 0<=int(count)<=1000000
        orders=[]
        for _ in range(int(count)):
            ident,side,q,ticks=f.readline().split()
            orders.append([ident,side,int(q),int(ticks)])
        stocks.append(dict(loc=int(l),name=name,state=state,halt=halt,orders=orders))
    return stocks
def b64(b):return base64.b64encode(b).decode()
with (o/'books.tsv').open() as f:
    for k,sec in enumerate((34260,43200,57300)):
        seq,frames=zip(*records[k])
        assert 0<len(seq)<=30000
        begin=sec*10**9
        initial=snapshot(f,k,'B')
        terminal=snapshot(f,k,'E')
        data=dict(begin=begin,end=begin+30*10**9,initial=initial,terminal=terminal,ordinals=seq,raw=b64(b''.join(frames)))
        payload=json.dumps(data,separators=(',',':')).encode()
        subprocess.run(['node',root/'check_clip.cjs'],input=payload,check=True)
        day['clips'].append(dict(begin=begin,last=int.from_bytes(frames[-1][7:13],'big'),count=len(seq),
            carried=sum(len(s['orders']) for s in initial),payload=b64(gzip.compress(payload,compresslevel=4,mtime=0))))
        del data,initial,terminal,payload
    assert not f.read()
script='globalThis.TT_DAY='+json.dumps(day,separators=(',',':'))+';'
script+=(site/'market.js').read_text()
script+=(root/'dates.js').read_text()
assert '</script' not in script.lower()
h=bundle()
h=h.replace('script-src ', "script-src 'sha256-"+b64(hashlib.sha256(script.encode()).digest())+"' ",1)
h=h.replace('<script>', '<script>'+script+'</script>\n<script>',1)
assert h.count('globalThis.TT_DAY=')==1
publish(root/f'day-{d}.html',h)
print('Packed',sum(day['market']),'regular hours updates',flush=True)
