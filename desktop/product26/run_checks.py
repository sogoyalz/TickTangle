from indexed import *
import time,sys
remaining=set(rows)
deadline=time.monotonic()+4200
while remaining:
 for d in sorted(remaining):
  if not (root/d/'catalog.json').exists():continue
  with (root/d/'verify.log').open('xb') as f:
   p=subprocess.run([sys.executable,'-B',root/'verify.py',d],stdout=f,stderr=subprocess.STDOUT)
   print(d,p.returncode,flush=True)
  remaining.remove(d)
 if time.monotonic()>deadline:raise TimeoutError()
 if remaining:time.sleep(5)
