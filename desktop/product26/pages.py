from indexed import *
import io
from verify import normalized
d='09'
symbol='NVDA'
counts=next(list(map(int,s.split()[1:])) for s in (prior/d/'activity.tsv').read_text().splitlines() if s.startswith(symbol+'\t'))
m=next(i for i,n in enumerate(counts) if n>60000)
start=(34200+60*m)*10**9
after=jobs=pages=messages=0
book=None
while True:
 clip=query(d,[symbol],start,start+60*10**9,after)
 if book is not None:check(normalized(book)==normalized(clip['initial']))
 book=clip['terminal']
 stream=io.BytesIO(base64.b64decode(clip['raw']))
 for seq in clip['ordinals']:
  check(seq>after);after=seq
  msg=stream.read(int.from_bytes(stream.read(2),'big'))
  jobs+=msg[:1] in b'AFECXDU'
  messages+=1
 pages+=1
 if len(clip['ordinals'])<30000:break
check(jobs==counts[m] and pages>=3)
print(d,symbol,'minute',m,'all',pages,'pages joined',messages,'messages',jobs,'displayed updates verified')
