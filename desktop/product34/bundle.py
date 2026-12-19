from verify_release import *
import tarfile
verify()
dest=base.parents[2]/'TickTangle-private'/'v1.0'
dest.mkdir(mode=0o700,exist_ok=True)
out=dest/'TickTangle-private-1.0.tar.gz'
with tarfile.open(out,'x:gz',compresslevel=2) as tar:
 for p in sorted(base.iterdir()):
  if p.is_file() and (p.name in files or p.suffix in ('.py','.md','.log','.js','.html','.css','.sh','.cjs','.json')):
   tar.add(p,arcname=p.name)
(out.parent/'SHA256SUMS').write_text(digest(out)+'  '+out.name+'\n')
