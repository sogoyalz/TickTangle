from indexed import *
import sys
def verify(d):
 validate(d)
 folder=root/d
 entries=catalog(d)['symbols']
 blocks=byte_count=ranges=0
 with (folder/'ranges').open('rb') as f:
  for sym,spec in entries.items():
   if spec is None:continue
   loc,off,n,pin=spec
   check(f.tell()==off)
   part=f.read(n)
   check(hashlib.sha256(part).hexdigest()==pin)
   ranges+=part.count(b'\n')
  check(not f.read(1))
 with (folder/'blocks.bin').open('rb') as f,(folder/'blocks.tsv').open('rb') as index:
  for line in index:
   loc,sym,off,n,plain,t,u,pin=line.split()
   check(f.tell()==int(off))
   data=f.read(int(n))
   check(len(data)==int(n) and hashlib.sha256(data).hexdigest()==pin.decode())
   blocks+=1
   byte_count+=len(data)
  check(not f.read(1))
 check(blocks==ranges)
 print(d,blocks,byte_count,'verified',flush=True)
for d in sys.argv[1:]:verify(d)
