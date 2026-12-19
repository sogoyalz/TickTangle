from indexed import *
d='09'
symbols=['AAPL','MSFT','NVDA']
start=34260*10**9
stop=start+30*10**9
data=[b'3\n']
blocks={s:[] for s in symbols}
with (root/d/'blocks.tsv').open() as f:
 for line in f:
  if not line.endswith('\n'):continue
  loc,name,rest=line.split('\t',2)
  if name in blocks:blocks[name].append((loc,rest))
for s,b in blocks.items():
 check(int(b[-1][1].split()[4])>=stop)
 data.append(f'{b[0][0]} {s} {len(b)}\n'.encode())
 data.extend(r.encode() for _,r in b)
p=subprocess.run([root/'query',root/d/'blocks.bin',str(start),str(stop)],input=b''.join(data),capture_output=True,check=True)
clip=decode(p.stdout,symbols,start,stop)
check(base64.b64decode(clip['raw'])==(prior/d/'clips.bin').read_bytes()[:len(base64.b64decode(clip['raw']))])
check(clip['ordinals']==[int(l.split()[1]) for l in (prior/d/'index.tsv').read_text().splitlines() if l.startswith('0 ')])
subprocess.run(['node',root/'check_clip.cjs'],input=json.dumps(clip).encode(),check=True)
print('Exact prefix match')
