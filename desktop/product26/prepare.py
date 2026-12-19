from indexed import *
import time
left=set(rows)
deadline=time.monotonic()+3600
while left:
 for d in sorted(left):
  if not (root/d/'manifest.json').exists():continue
  prepare(d)
  left.remove(d)
 if time.monotonic()>deadline:raise TimeoutError(left)
 if left:time.sleep(4)
(root/'pins.json').write_text(json.dumps({d:digest(root/d/'catalog.json') for d in rows},indent=2))
