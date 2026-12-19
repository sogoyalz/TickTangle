import sys
sys.path.insert(0,'../product26')
from indexed import query,rows,json
from collections import Counter
def depth(day):
 clip=query(day,['AAPL'],40387*10**9,40392*10**9)
 assert len(clip['ordinals'])<30000
 bids=Counter()
 asks=Counter()
 for ident,side,qty,price in clip['terminal'][0]['orders']:
  (bids if side=='B' else asks)[price]+=qty
 b=sorted(bids,reverse=True)[:10]
 a=sorted(asks)[:10]
 assert len(b)==len(a)==10
 return [[bids[x],x/10000,y/10000,asks[y]] for x,y in zip(b,a)]
with open('expected.json','w') as f:json.dump({d:depth(d) for d in rows},f)
