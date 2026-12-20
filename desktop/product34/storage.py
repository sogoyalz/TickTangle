import os,sqlite3,json,re,time,stat
from contextlib import closing
from pathlib import Path
def require(ok):
 if not ok:raise ValueError('Invalid workspace selection')
def validate(v):
 require(type(v)==dict)
 kind=v.get('kind')
 def number(k,a,b):require(type(v[k])==int and a<=v[k]<=b)
 def stock(s):return isinstance(s,str) and re.fullmatch(r'[A-Z0-9][A-Z0-9.=^+/$#*-]{0,7}',s)
 if kind=='placement':
  require(set(v)=={'kind','filter','sort','search','compact'})
  number('filter',0,4);number('sort',0,3)
  require(isinstance(v['search'],str) and len(v['search'])<=16 and type(v['compact'])==bool)
  return
 require(kind in ('replay','compare'))
 require(set(v)=={'kind','days','symbols','start','length','at','after','focus'})
 number('start',34200,57599);number('after',0,1000000000)
 require(type(v['length'])==int and v['length'] in (1,5,10,30,60))
 days,names=v['days'],v['symbols']
 require(type(days)==type(names)==list and all(d in ['08','09','10','11','12','16','17','18'] for d in days) and all(stock(s) for s in names))
 if kind=='compare':
  require(len(days)==len(names)==2 and len(set(zip(days,names)))==2 and v['after']==0 and v['focus']=='')
  number('at',v['start']*10**9,min(57600,v['start']+v['length'])*10**9-1)
 else:
  require(len(days)==1 and 1<=len(names)<=3 and len(set(names))==len(names) and v['focus'] in names)
  number('at',1,30000)
def run(db,a):
 require(type(a)==dict)
 op=a['op']
 # Create privately before SQLite can write any data, even under umask 022.
 fd=os.open(db,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
 try:
  info=os.fstat(fd)
  require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and info.st_uid==os.getuid())
  if info.st_mode&0o077:os.fchmod(fd,0o600)
 finally:
  os.close(fd)
 with closing(sqlite3.connect(db,timeout=5)) as c,c:
  c.execute('pragma secure_delete=on')
  c.execute('create table if not exists items(id integer primary key autoincrement,name text unique,payload text,created int)')
  c.execute('create table if not exists settings(id integer primary key,history int)')
  c.execute('begin immediate')
  # Only one explicit opt-in is valid, even after partial settings corruption.
  enabled=c.execute("""select count(*)=1 and count(case when id=1 and
      typeof(history)='integer' and history=1 then 1 end)=1 from settings""").fetchone()[0]==1
  if op=='history':
   require(type(a['on'])==bool)
   enabled=a['on']
   c.execute('delete from settings')
   c.execute('insert into settings values(1,?)',(enabled,))
  elif op=='clear':c.execute('delete from items where name is null')
  elif op=='delete':
   require(type(a['id'])==int)
   c.execute('delete from items where id=?',(a['id'],))
  elif op in ('save','record','rename'):
   name=None
   if op!='record':
    require(type(a['name'])==str)
    name=a['name'].strip()
    require(0<len(name)<=64 and name.isprintable())
    if op=='rename':require(type(a['id'])==int)
    if c.execute('select 1 from items where name=? and id!=?',(name,a['id'] if op=='rename' else -1)).fetchone():raise ValueError('Name already exists')
   if op=='rename':
    require(type(a['id'])==int)
    require(c.execute('update items set name=? where id=? and name is not null',(name,a['id'])).rowcount==1)
   elif name or enabled:
    validate(a['value'])
    data=json.dumps(a['value'],sort_keys=True)
    if name:require(c.execute('select count(name) from items').fetchone()[0]<100)
    else:c.execute('delete from items where name is null and payload=?',(data,))
    c.execute('insert into items(name,payload,created) values(?,?,?)',(name,data,int(time.time())))
    c.execute('delete from items where id in (select id from items where name is null order by id desc limit -1 offset 20)')
  else:require(op=='list')
  items=[]
  invalid=0
  for i,name,raw,created in c.execute('select id,cast(name as blob),cast(payload as blob),case when typeof(created)=\'integer\' then created end from items order by id desc'):
   try:
    if name is not None:
     name=name.decode('utf8')
     require(0<len(name)<=64 and name.isprintable())
    require(type(created)==int and created>=0 and type(raw)==bytes)
    value=json.loads(raw.decode('utf8'))
    validate(value)
   except (ValueError,TypeError,KeyError,RecursionError):
    invalid+=1
    continue
   items.append(dict(id=i,name=name,value=value,created=created))
  return dict(enabled=enabled,items=items,invalid_count=invalid)
