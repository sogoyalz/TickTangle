from common import *
import base64,gzip,struct,re
app=(root/'index.html').read_text()
data=json.JSONDecoder().raw_decode(app.split('const archive=',1)[1])[0]
assert list(data['dates'])==list(rows)
directory={}
for d,row in rows.items():
 folder=validate(d)
 actual={}
 for line in (folder/'activity.tsv').read_text().splitlines():
  name,*counts=line.split('\t')
  assert name not in actual
  actual[name]=struct.pack('<390I',*map(int,counts))
 assert len(actual)==int(row['symbols'])
 ranks=sorted([[n,sum(struct.unpack('<390I',v))] for n,v in actual.items()],key=lambda p:(-p[1],p[0]))
 assert data['dates'][d]['leaders']==ranks[:10]
 for name,v in actual.items():directory.setdefault(name,{})[d]=v
 html=(root/f'day-{d}.html').read_text()
 clip=json.JSONDecoder().raw_decode(html.split('globalThis.TT_DAY=',1)[1])[0]
 assert clip['date']==row['date'] and clip['market']==data['dates'][d]['market']
 assert [v['begin'] for v in clip['clips']]==[34260*10**9,43200*10**9,57300*10**9]
 assert [v['count'] for v in clip['clips']]==[sum(x.startswith(str(i)+' ') for x in (folder/'index.tsv').read_text().splitlines()) for i in range(3)]
 if d=='12':
  for n in ['minutes.tsv','index.tsv','clips.bin']:
   assert pin(folder/n)==pin(root.parent/'product24'/n),n
 print(d,'symbols',len(actual),'updates',sum(clip['market']),'clip events',sum(c['count'] for c in clip['clips']))
assert directory.keys()==data['lookup'].keys()
for name,values in directory.items():
 listed,compressed=data['lookup'][name]
 assert listed==list(values)
 assert gzip.decompress(base64.b64decode(compressed,validate=True))==b''.join(values.get(d,bytes(1560)) for d in rows)
print('All minute vectors round-trip',len(directory),sum(map(len,directory.values()))*390)
