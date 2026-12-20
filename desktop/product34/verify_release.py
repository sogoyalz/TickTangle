from pathlib import Path
import hashlib,json,os,sys
base=Path(__file__).resolve().parent
root=base.parent/'product26'
days='08 09 10 11 12 16 17 18'.split()
files='source-inventory.json Open-TickTangle.command verify_release.py server.py fast.py storage.py monitor.py indexed.py query index.html home.html compare.html replay.html placement.html'.split()+['day-'+d+'.html' for d in days]+['../product26/'+n for n in ('pins.json','sessions.tsv','sources.json')]
def digest(p):
 if p.is_symlink() or not p.is_file():raise ValueError("Invalid release file")
 h=hashlib.sha256()
 with p.open('rb') as f:
  for block in iter(lambda:f.read(1048576),b''):h.update(block)
 return h.hexdigest()
def verify():
 if (base/'release.json').is_symlink():raise ValueError('Indirect manifest')
 pins=json.loads((base/'release.json').read_text())
 if type(pins)!=dict or set(pins)!=set(files):raise ValueError('Incomplete release inventory')
 for name,expected in pins.items():
  if digest(base/name)!=expected:raise ValueError('File changed — '+name)
 if not os.access(base/'query',os.X_OK):raise ValueError('Replay engine is not executable')
 if not (base.parent/'product29').is_dir():raise ValueError('Saved workspace directory missing')
 catalogs=json.loads((root/'pins.json').read_text())
 for day in days:
  folder=root/day
  meta=json.loads((folder/'manifest.json').read_text())
  catalog=json.loads((folder/'catalog.json').read_text())
  if (digest(folder/'catalog.json')!=catalogs[day] or digest(folder/'manifest.json')!=catalog['pin']
      or (folder/'blocks.bin').stat().st_size!=meta['bytes']
      or (folder/'ranges').stat().st_size!=max(v[1]+v[2] for v in catalog['symbols'].values() if v)
      or digest(folder/'activity.tsv')!=meta['files']['activity.tsv']):
   raise ValueError('Index mismatch on December '+day)
if __name__=='__main__':
 try:verify()
 except Exception as err:
  sys.exit('TickTangle cannot start. Restore the matching private files and retry. '+str(err))
 print('TickTangle 1.0.5 · Application and eight index inventories checked.')
