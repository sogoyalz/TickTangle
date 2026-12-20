"""Local inventory, integrity checks and supervised development replay."""
import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python/analysis'))
import study
from receipt import require, validate_receipt
from replay_receipt import write_receipt

SIZES = dict(zip(study.DEV+study.TEST, (
    8775891119,7929915419,11557662295,10471034001,12551644054,
    11686489681,12769140400,11852421185)))
MIB = 1 << 20
LIMIT = 100 * 1024 * MIB
HOME = ROOT/'build/control-center'


def name(day):
    return datetime.strptime(day,'%Y-%m-%d').strftime('S%m%d%y-v50.txt.gz')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def atomic(path, raw):
    staging = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            staging = Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(staging, path)
        staging = None
    finally:
        if staging is not None:
            staging.unlink(missing_ok=True)


def save(path, data):
    atomic(path,(json.dumps(data,sort_keys=True,allow_nan=False)+'\n').encode())


def stamp(path):
    require(path.resolve()==path.absolute() and path.is_file(),'Expected a direct regular file')
    s=path.stat()
    return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]


def scan(path, expected, callback, limit=LIMIT):
    identity=stamp(path)
    require(identity[2]==expected,'Wrong compressed size')
    compressed=hashlib.sha256()
    expanded=hashlib.sha256()
    length=0
    class Reader:
        def read(self,n=-1):
            b=f.read(n)
            compressed.update(b)
            return b
    callback(0,expected)
    with path.open('rb') as f, gzip.GzipFile(fileobj=Reader(),mode='rb') as g:
        while chunk:=g.read(2*MIB):
            length+=len(chunk)
            require(length<=limit,'Expansion limit exceeded')
            expanded.update(chunk)
            callback(f.tell(),expected)
        require(f.tell()==expected and length>0 and stamp(path)==identity,'Changed or empty archive')
    return dict(identity=identity,sha256=compressed.hexdigest(),stream_sha256=expanded.hexdigest(),
                expanded_bytes=length,verified_at=now())


@contextmanager
def locked(root):
    root.mkdir(parents=True,mode=0o700,exist_ok=True)
    require(root.resolve()==root.absolute() and not root.stat().st_mode & 0o077,'Private direct folder required')
    with (root/'lock').open('a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def resources():
    # Instantaneous OS samples, the worker group is measured separately.
    lines=subprocess.check_output(['ps','-axo','pid=,ppid=,%cpu=,rss='],text=True).splitlines()
    rows=[s.split() for s in lines]
    mine=[r for r in rows if len(r)==4 and str(os.getpid())==r[0]]
    return dict(cpu=round(sum(float(r[2]) for r in mine),1),rss=sum(int(r[3]) for r in mine)*1024)


class Center:
    def __init__(self,root,source):
        self.root=root
        self.source=source
        self.journal=root/'attempts'
        self.journal.mkdir(exist_ok=True)
        self.records={}
        for file in self.journal.glob('*.json'):
            job=json.loads(file.read_bytes())
            if job['status']=='Running':
                job.update(status='Interrupted',ended=now(),reason='Previous process stopped before completion')
                save(file,job)
            self.records[file.stem]=job
        self.active=None
        self.last=0
        self.watch=False
        atomic(root/'index.html',(ROOT/'tools/control_center.html').read_bytes())

    def rows(self):
        rows=[]
        seen={}
        for day,size in SIZES.items():
            p=self.source/name(day)
            row=dict(day=day,expected=size,bytes=0,state='Missing',role='Development' if day in study.DEV else 'Held out')
            rows.append(row)
            if p.is_symlink():
                row['state']='Rejected'
                continue
            if not p.exists():
                continue
            try:
                ident=stamp(p)
            except (OSError,ValueError):
                row['state']='Rejected'
                continue
            row.update(bytes=ident[2],identity=ident)
            row['state']='Incomplete' if ident[2]<size else 'Size mismatch' if ident[2]>size else 'Ready'
            if row['state']!='Ready':
                continue
            prior=[j for j in self.records.values() if j['kind']=='Integrity' and j['label']==day
                   and j['identity']==ident]
            if not prior:
                continue
            latest=max(prior,key=lambda j:j['order'])
            status=latest['status']
            if status=='Complete':
                result=latest['result']
                row.update(state='Verified',**result)
                key=result['stream_sha256']
                if key in seen:
                    seen[key]['state']=row['state']='Duplicate'
                seen[key]=row
            elif status!='Interrupted':
                row['state']='Checking' if status=='Running' else 'Failed'
        return rows

    def publish(self,live=True):
        recent=sorted(self.records.values(),key=lambda j:j['order'],reverse=True)
        state=dict(updated=now(),live=live,watch=self.watch,free=shutil.disk_usage(self.root).free,
                   rows=self.rows(),active=self.active,history=recent[:100],
                   last_replay=next((j for j in recent if j['kind']!='Integrity' and j['status']=='Complete'),None))
        if live:
            try:
                state.update(resources())
            except (OSError,ValueError,subprocess.SubprocessError):
                usage=resource.getrusage(resource.RUSAGE_SELF)
                state.update(peak=usage.ru_maxrss*(1 if sys.platform=='darwin' else 1024),
                             cpu_seconds=round(usage.ru_utime+usage.ru_stime,2))
        atomic(self.root/'status.js',('window.updateCenter('+json.dumps(state,allow_nan=False)+');\n').encode())

    def progress(self,done,total,stage='Checking gzip',force=False):
        current=time.monotonic()
        if self.active.get('stage')!=stage:
            self.start=current
            force=True
        if not force and current-self.last<1:
            return
        rate=done/max(current-self.start,.001)
        self.active.update(stage=stage,done=done,total=total,rate=rate,
                           eta=(total-done)/rate if total and rate and done<total else None)
        self.last=current
        self.publish()

    def attempt(self,kind,label,identity,action):
        uid=uuid.uuid4().hex
        job=dict(kind=kind,label=label,identity=identity,status='Running',started=now(),order=time.time_ns(),id=uid)
        path=self.journal/(uid+'.json')
        save(path,job)
        self.records[uid]=self.active=job
        print(kind,label,uid,flush=True)
        try:
            result=action()
            if kind=='Integrity':
                require(identity==result['identity'],'Source changed before scan')
            if job.get('total'):
                job.update(done=job['total'],eta=0)
            job.update(status='Complete',result=result)
        except BaseException as exc:
            job.update(status='Interrupted' if isinstance(exc,KeyboardInterrupt) else 'Failed',
                       reason=type(exc).__name__+' '+str(exc)[:240])
            raise
        finally:
            job['ended']=now()
            save(path,job)
            self.active=None
            self.publish()

    def inspect(self,force=False):
        for row in self.rows():
            if row['state']=='Ready' or (force and row['state'] in ('Verified','Duplicate','Failed')):
                day=row['day']
                try:
                    self.attempt('Integrity',day,row['identity'],
                                 lambda:scan(self.source/name(day),row['expected'],self.progress))
                except (OSError,EOFError,ValueError,zlib.error) as exc:
                    print(day,exc,file=sys.stderr)
        rows=self.rows()
        draft=dict(schema=1,scope='nasdaq_v1',sessions={r['day']:dict(file=name(r['day']),provider='Nasdaq',
                   authorization='',source_id='',sha256=r['sha256'],stream_sha256=r['stream_sha256'])
                   for r in rows if r['state']=='Verified'})
        file=self.root/'inventory.draft.json'
        if not file.exists() or json.loads(file.read_bytes())!=draft:
            save(file,draft)
        self.publish()
        return rows


def replay_worker(path,exe,folder,expected,market):
    """Isolate native scratch, receipt and SQLite pages in an attempt folder."""
    os.setsid()
    os.environ.update(TMPDIR=str(folder),SQLITE_TMPDIR=str(folder))
    tempfile.tempdir=str(folder)
    with (folder/'native.log').open('xb') as log:
        os.dup2(log.fileno(),2)
    def update(stage,done,total):
        save(folder/'progress.json',dict(stage=stage,done=done,total=total))
    try:
        size=path.stat().st_size
        frames=None
        if market:
            update('Checking session markers',0,0)
            frames=study.inspect_source(path,expected,True)['frames']
        update('Feeding native engine',0,size)
        class Input:
            def open(self,mode):
                self.file=path.open(mode)
                self.last=0
                return self
            def __enter__(self):
                return self
            def __exit__(self,*args):
                self.file.close()
            def read(self,n):
                block=self.file.read(n)
                if time.monotonic()-self.last>.5 or not block:
                    update('Feeding native engine' if block else 'Finishing replay',self.file.tell(),size)
                    self.last=time.monotonic()
                return block
        receipt=folder/'receipt.tsv'
        start=time.monotonic()
        with receipt.open('xb') as f:
            write_receipt(exe,Input(),300,2,f)
        elapsed=time.monotonic()-start
        update('Checking receipt',0,0)
        totals={}
        checked=0
        def consume(fields):
            nonlocal checked
            if fields[0]=='totals':
                totals.update(intrinsic=int(fields[7]),recoverable=int(fields[8]),jobs=int(fields[3]))
            if fields[0]=='job':
                checked+=1
                if checked%50000==0:
                    update('Validating jobs',checked,totals['jobs'])
        meta=validate_receipt(receipt,consume)
        require(meta['archive_sha256']==expected['sha256'] and checked==meta['jobs'] and
                meta['workers']==2 and meta['cost_ns']==300,'Replay identity mismatch')
        require(frames is None or frames==meta['messages'],'Frame inventory changed')
        result={k:meta[k] for k in ('archive_sha256','receipt_sha256','eligible','messages','censored')}
        result.update(totals,symbols=len(meta['symbols']),seconds=elapsed,
                      throughput=round(meta['messages']/elapsed),workers=2,cost_ns=300)
        save(folder/'verified.json',result)
    except BaseException as exc:
        save(folder/'error.json',dict(reason=type(exc).__name__+' '+str(exc)[:240]))
        raise


def supervise(center,path,exe,folder,expected,market,reserve,memory):
    import multiprocessing
    identity=stamp(path)
    require(shutil.disk_usage(folder).free>reserve,'Disk reserve reached')
    if market:
        resources()  # Require process monitoring on full historical files.
    worker=multiprocessing.get_context('spawn').Process(target=replay_worker,args=(path,exe,folder,expected,market))
    center.progress(0,0,'Starting replay')
    worker.start()
    try:
        while worker.is_alive():
            worker.join(.35)
            require(shutil.disk_usage(folder).free>reserve,'Disk reserve reached')
            if worker.is_alive():
                try:
                    stats=group_usage(worker.pid)
                    center.active.update(stats)
                    center.active['max_rss']=max(center.active.get('max_rss',0),stats['worker_rss'])
                    require(stats['worker_rss']<=memory,'Replay memory budget reached')
                except (OSError,subprocess.SubprocessError):
                    if market:
                        raise
                    center.active['worker_stats']='Unavailable'
            progress=folder/'progress.json'
            if progress.exists():
                center.progress(**json.loads(progress.read_bytes()))
        if worker.exitcode:
            error=folder/'error.json'
            raise ValueError(json.loads(error.read_bytes())['reason'] if error.exists() else
                             'Replay exited '+str(worker.exitcode))
        require(identity==stamp(path),'Source changed during replay')
        return json.loads((folder/'verified.json').read_bytes())
    finally:
        if worker.is_alive() or worker.exitcode:
            try:
                os.killpg(worker.pid,signal.SIGKILL)
            except ProcessLookupError:
                if worker.is_alive():
                    worker.kill()
            worker.join()


def group_usage(group):
    raw=subprocess.check_output(['ps','-axo','pgid=,%cpu=,rss='],text=True)
    rows=[line.split() for line in raw.splitlines() if line.split()[:1]==[str(group)]]
    return dict(worker_cpu=round(sum(float(r[1]) for r in rows),1),
                worker_rss=sum(int(r[2]) for r in rows)*1024)


def authorize(source,day,inventory,pin,rows):
    require(day in study.DEV,'Held-out sessions cannot be replayed here')
    require(inventory and pin and inventory.is_file() and not inventory.is_symlink(),
            'Provide a reviewed inventory and separately retained pin')
    manifest=study.load(inventory,pin)
    dates=[day] if set(manifest['sessions'])=={day} else study.DEV+study.TEST
    study.check_inventory(manifest,dates)
    require(manifest['scope']=='nasdaq_v1','Historical inventory required')
    entry=manifest['sessions'][day]
    row=next(r for r in rows if r['day']==day)
    require(row['state']=='Verified' and all(entry[k]==row[k] for k in ('sha256','stream_sha256')),
            'Inventory does not match verified archive')
    return source/entry['file'],entry


def replay(center,args):
    exe=args.executable.absolute()
    market=args.action=='pilot'
    samples=json.loads((ROOT/'website/samples.js').read_text().split(' = ',1)[1].strip()[:-1])
    labels=[args.day] if market else [s['name'] for s in samples]
    for index,label in enumerate(labels):
        def execute():
            folder=center.root/center.active['id']
            folder.mkdir(mode=0o700)
            require(exe.is_file() and os.access(exe,os.X_OK),'Missing replay_rows executable')
            binary=study.sha(exe)
            if market:
                require(args.authorized,'Explicit local research permission required')
                path,entry=authorize(center.source,label,args.inventory,args.pin,center.rows())
            else:
                path=folder/'fixture.gz'
                atomic(path,gzip.compress(base64.b64decode(samples[index]['data'],validate=True),mtime=0))
                entry=dict(sha256=study.sha(path))
            save(folder/'plan.json',dict(executable_sha256=binary,archive_sha256=entry['sha256'],
                 inventory_pin=args.pin if market else None,release_authorized=False,
                 memory_mib=args.memory_mib,reserve_mib=args.reserve_mib))
            result=supervise(center,path,exe,folder,entry,market,args.reserve_mib*MIB,args.memory_mib*MIB)
            if market:
                require(study.sha(args.inventory)==args.pin,'Inventory changed during replay')
            require(binary==study.sha(exe),'Executable changed during replay')
            return result
        center.attempt('Historical pilot' if market else 'Synthetic',label,None,execute)


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=Path.home()/'Downloads')
    parser.add_argument('--output',type=Path,default=HOME)
    parser.add_argument('--open',action='store_true',help='Open the local dashboard on macOS')
    actions=parser.add_subparsers(dest='action',required=True)
    scan_cmd=actions.add_parser('scan')
    scan_cmd.add_argument('--recheck',action='store_true')
    scan_cmd.add_argument('--minutes',type=int,default=0)
    for kind in ('demo','pilot'):
        sub=actions.add_parser(kind)
        sub.add_argument('--executable',type=Path,default=ROOT/'build/release/replay_rows')
        sub.add_argument('--reserve-mib',type=int,default=20480 if kind=='pilot' else 256)
        sub.add_argument('--memory-mib',type=int,default=4096)
        if kind=='pilot':
            sub.add_argument('--day',choices=study.DEV,required=True)
            sub.add_argument('--inventory',type=Path,required=True)
            sub.add_argument('--pin',required=True)
            sub.add_argument('--authorized',action='store_true',required=True)
    args=parser.parse_args()
    root=args.output.absolute()
    with locked(root):
        center=Center(root,args.source.absolute())
        print(root/'index.html',flush=True)
        if args.open:
            center.publish()
            subprocess.run(['open',str(root/'index.html')],check=True)
        try:
            if args.action=='scan':
                require(0<=args.minutes<=1440,'Invalid watch duration')
                center.watch=bool(args.minutes)
                deadline=time.monotonic()+args.minutes*60
                first=True
                while True:
                    rows=center.inspect(first and args.recheck)
                    first=False
                    if time.monotonic()>=deadline or all(r['state']=='Verified' for r in rows[:5]):
                        break
                    time.sleep(5)
                require(all(r['state'] in ('Verified','Missing','Incomplete') for r in rows),
                        'Review failed or conflicting sessions')
            else:
                require(args.memory_mib>0 and args.reserve_mib>0,'Positive resource budgets required')
                replay(center,args)
        finally:
            center.watch=False
            center.publish(False)


if __name__=='__main__':
    main()
