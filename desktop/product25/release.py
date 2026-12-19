"""Publish a fresh owner-only directory only after validating every file."""
from common import *
import subprocess,tempfile,shutil
dest=root/'TickTangle'
if dest.exists():raise FileExistsError(dest)
subprocess.run([sys.executable,'-B',root/'verify.py'],check=True)
with tempfile.TemporaryDirectory(dir=root) as temp:
 staging=Path(temp)/'TickTangle'
 staging.mkdir()
 for n in ['index.html']+[f'day-{d}.html' for d in rows]:
  src=root/n
  shutil.copyfile(src,staging/n)
  assert pin(src)==pin(staging/n)
 shutil.copyfile(root/'START_HERE.md',staging/'START_HERE.md')
 sums=''.join(f'{pin(f)}  {f.name}\n' for f in sorted(staging.iterdir()))
 (staging/'SHA256SUMS').write_text(sums)
 staging.rename(dest)
print('Private directory verified')
