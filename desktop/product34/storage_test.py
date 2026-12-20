import os
from storage import run
from tempfile import TemporaryDirectory
from pathlib import Path
with TemporaryDirectory() as temp:
 db=Path(temp)/'check.sqlite'
 def op(key,**kw):return run(db,dict(op=key,**kw))['items']
 v=dict(kind='replay',days=['08'],symbols=['MSFT'],focus='MSFT',start=34500,length=5,at=1,after=0)
 old=os.umask(0o022)
 try:
  assert not op('record',value=v)
 finally:
  os.umask(old)
 assert db.stat().st_mode&0o077==0
 db.chmod(0o644)
 assert not op('list')
 assert db.stat().st_mode&0o077==0
 item=op('save',name='test',value=v)[0]
 assert op('rename',id=item['id'],name='new')[0]['name']=='new'
 op('history',on=True)
 for n in range(25):op('record',value=dict(v,at=n+1))
 assert len(op('record',value=dict(v,at=25)))==21
 assert len(op('clear'))==1
 for val in [dict(v,raw='no'),dict(v,at=0),dict(v,days=['01']),dict(v,focus='QQQ'),dict(v,symbols=['MSFT','MSFT'])]:
  try:op('save',name='bad',value=val)
  except ValueError:pass
  else:raise AssertionError()
 assert not op('delete',id=item['id'])
 assert db.stat().st_mode&0o077==0
 print('History disabled, opt-in, deduplication, pruning, clearing, rename, deletion, permissions and 5 rejection cases passed')
