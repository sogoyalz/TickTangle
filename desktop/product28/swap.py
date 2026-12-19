from fit import *
from bisect import bisect_left,bisect_right
def swaps():
 text,stats=train()
 cpu={s:int(a) for s,a,b in (l.split() for l in text.splitlines())}
 m=cpu.copy()
 counts={s:[0]*4 for s in m};buckets=defaultdict(Counter)
 for i,d in enumerate(days):
  for line in (old/(d+'.tsv')).read_text().splitlines():
   k,s,n=line.split()
   if k=='T':counts[s][i]=int(n)
   else:buckets[i,int(k)][s]=int(n)
 volume={s:sum(v) for s,v in counts.items()}
 gap=[x['load'][0]-x['load'][1] for x in stats['cpu'].values()]
 caps=[max(abs(gap[i]),sum(x['load'])//200) for i,x in enumerate(stats['cpu'].values())]
 limit=sum(volume.values())//1000
 diff={k:sum(n*(1-2*m[s]) for s,n in c.items()) for k,c in buckets.items()}
 size={k:sum(c.values()) for k,c in buckets.items()}
 def score(k,g):return cost((size[k]+g)//2,(size[k]-g)//2)
 active=defaultdict(list)
 for k,g in diff.items():
  if size[k]>333:
   for s in buckets[k]:active[s].append(k)
 syms=sorted(m,key=lambda s:(volume[s],s));vol=[volume[s] for s in syms]
 history=[];used=set();tested=0
 for s in sorted(active,key=lambda s:(-volume[s],s)):
  if s in used:continue
  sign=1-2*m[s]
  center=volume[s]-sign*sum(gap)/2
  best=None
  for r in syms[bisect_left(vol,center-limit/2):bisect_right(vol,center+limit/2)]:
   if m[r]==m[s] or r in used:continue
   new=[g+2*sign*(b-a) for g,a,b in zip(gap,counts[s],counts[r])]
   if any(abs(v)>c for v,c in zip(new,caps)):continue
   tested+=1
   delta=[0]*4;changes={}
   for k in set(active[s]+active.get(r,[])):
    g=diff[k];h=g+2*sign*(buckets[k][r]-buckets[k][s])
    delta[k[0]]+=score(k,h)-score(k,g);changes[k]=h
   if max(delta)<=0 and sum(delta)<0:
    item=(sum(delta),abs(sum(new)),r,new,changes)
    if best is None or item[:3]<best[:3]:best=item
  if best:
   gain,_,r,gap,change=best
   diff.update(change);used.update((s,r));m[s]^=1;m[r]^=1;history.append([s,r,gain])
 # Recalculate every bucket, including previously balanced ones, before accepting.
 objectives=[]
 for i,d in enumerate(days):
  actual=sum(cost(*(sum(n for s,n in c.items() if m[s]==w) for w in range(2))) for k,c in buckets.items() if k[0]==i)
  check(actual<=stats['cpu'][d]['objective'])
  check(gap[i]==sum((1-2*m[s])*v[i] for s,v in counts.items()) and abs(gap[i])<=caps[i])
  objectives.append(actual)
 check(abs(sum(gap))<=limit)
 check(sum(objectives)==sum(x['objective'] for x in stats['cpu'].values())+sum(x[2] for x in history))
 return dict(tested=tested,history=history,objectives=objectives,gaps=gap),m
if __name__=='__main__':
 result,m=swaps()
 (o/'swap.json').write_text(json.dumps(result,indent=2))
 (o/'swap.tsv').write_text(''.join(f'{s}\t{m[s]}\n' for s in sorted(m)))
 print(result['tested'],len(result['history']),result['objectives'])
