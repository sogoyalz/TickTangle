from common import *
import time,subprocess
from index import build
remaining=set(rows)
deadline=time.monotonic()+1800
while remaining:
 for d in sorted(remaining):
  folder=root/d
  if not (folder/'manifest.json').exists():continue
  with (folder/'package.log').open('ab') as log:
   subprocess.run([sys.executable,'-B',root/'pack.py',d],stdout=log,stderr=subprocess.STDOUT,check=True)
  remaining.remove(d)
  print('Packaged',d,flush=True)
 if time.monotonic()>deadline:raise TimeoutError(remaining)
 if remaining:time.sleep(3)
build()
