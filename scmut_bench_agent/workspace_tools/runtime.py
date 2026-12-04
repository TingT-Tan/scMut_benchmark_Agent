"""Execution-environment checks and read-only reference identity; no science rules."""
import hashlib,json,time,subprocess,os
from pathlib import Path
from .safety import SafeFS

class CheckFailure(ValueError):
    def __init__(self,errors,diagnostics=None):
        self.errors=errors;self.diagnostics=diagnostics
        super().__init__('; '.join(e.get('code','check')+': '+e['message'] for e in errors))

def identity(path):
    s=Path(path).stat();return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]

def fd_identity(f):
    s=os.fstat(f.fileno());return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]

def safe_identity(fs,path):
    with fs.open(path) as f:return fd_identity(f)

def reference_record(fs,path,settings):
    cache=Path(settings['output_root'])/'reference_hashes';cache.mkdir(parents=True,exist_ok=True,mode=0o700)
    with fs.open(path) as f:
        stamp=fd_identity(f);key=hashlib.sha256(json.dumps([str(path),stamp]).encode()).hexdigest();entry=cache/(key+'.json')
        if entry.is_file():record=json.loads(entry.read_text())
        else:
            h=hashlib.sha256()
            while b:=f.read(1024*1024):h.update(b)
            if fd_identity(f)!=stamp:raise ValueError('Reference changed while hashing: '+str(path))
            record={'source':str(path),'snapshot':str(path),'bytes':stamp[2],'sha256':h.hexdigest(),'identity':stamp,'read_only_reference':True}
            tmp=entry.with_suffix('.'+str(os.getpid())+'.tmp');tmp.write_text(json.dumps(record));tmp.replace(entry)
    if record['identity']!=safe_identity(fs,path):raise ValueError('Reference identity changed: '+str(path))
    return record

def verify(records,work,reference_root=None):
    fs=SafeFS([work]+([reference_root] if reference_root else []))
    roots={r['reference_root'] for r in records if r.get('reference_root')}
    for root in roots:
        expected={r['source'] for r in records if r.get('reference_root')==root}
        actual=set()
        for p,kind in fs.walk(root,max_files=10000,max_depth=30):
            if kind!='file':raise ValueError('Reference directory contains a symlink')
            actual.add(str(p))
        if actual!=expected:raise ValueError('Reference SDF membership changed; create a new plan')
    for r in records:
        if r.get('read_only_reference'):
            with fs.open(r['source']) as f:
                h=hashlib.sha256()
                while b:=f.read(1024*1024):h.update(b)
            if safe_identity(fs,r['source'])!=r['identity'] or h.hexdigest()!=r['sha256']:raise ValueError('Reference changed since inspection; create a new plan: '+r['source'])
        else:
            h=hashlib.sha256()
            with Path(r['snapshot']).open('rb') as f:
                while b:=f.read(1024*1024):h.update(b)
            if h.hexdigest()!=r['sha256']:raise ValueError('Input snapshot changed; create a new check')

def preflight(settings,session):
    key=[str(settings['sif']),identity(settings['sif']),settings['singularity'],settings.get('reference_root')]
    if settings.get('_preflight_key')==key:return
    from .broker import container_command
    p=subprocess.run(container_command(settings,session)[:-3]+['python3','-c',"import shutil,json; x={n:shutil.which(n) for n in ['rtg','bcftools','Rscript']};print(json.dumps(x));raise SystemExit(not all(x.values()))"],capture_output=True,text=True,timeout=60)
    Path(session,'container_preflight.json').write_text(json.dumps({'exit':p.returncode,'tools':p.stdout.strip(),'stderr':p.stderr[-2000:]},indent=2))
    if p.returncode:raise CheckFailure([{'code':'container_backend_unavailable','message':'Required rtg/bcftools/Rscript unavailable in configured SIF; inspect container_preflight.json'}])
    if settings.get('reference_root'):
        from ..launch import inspect_reference
        inspect_reference(settings,session)
    settings['_preflight_key']=key

def inspect_container(cfg,dest,snap,settings):
    from .broker import container_command
    dest.mkdir(parents=True,exist_ok=True);config=dest/'config.json';config.write_text(json.dumps(snap.convert(cfg)))
    rel=lambda p:'/job/'+str(p.relative_to(snap.session))
    script="import json,sys;from scmut_bench_agent.engine import Engine;c=json.load(open(sys.argv[1]));e=Engine(c,sys.argv[2]);r=e.inspect();print(json.dumps({'errors':r['errors']}))"
    cmd=container_command({**settings,'reference_binds':snap.binds},snap.session)[:-3]+['python3','-c',script,rel(config),rel(dest)]
    p=subprocess.run(cmd,capture_output=True,text=True,timeout=settings.get('job_timeout',1200));(dest/'container_inspection.log').write_text(p.stdout+'\n'+p.stderr)
    if p.returncode:raise CheckFailure([{'code':'container_inspection_failed','message':'Inspection subprocess failed; see '+str(dest/'container_inspection.log')}],str(dest))
    return json.loads((dest/'findings.json').read_text())


def request_fingerprint(fs,work,settings,args):
    records=[]
    for path,kind in fs.walk(work,settings['max_files']):
        records.append([str(path),kind,safe_identity(fs,path) if kind=='file' else None])
    root=settings.get('reference_root')
    if root:
        for path,kind in fs.walk(root,max_files=10000,max_depth=30):
            records.append([str(path),kind,safe_identity(fs,path) if kind=='file' else None])
    return hashlib.sha256(json.dumps([args,records,identity(settings['sif'])],sort_keys=True).encode()).hexdigest()

def cleanup_failed(session,settings,error):
    import shutil
    session=Path(session);raw=settings.pop('_active_snapshot',None)
    if not raw:return None
    stage=Path(raw)
    if stage.parent!=session/'staging' or stage.is_symlink():raise ValueError('Invalid owned failure cleanup path')
    dest=session/'checks'/stage.name;dest.mkdir(parents=True,exist_ok=True)
    for name in ['host','input_records.json','check_summary.json']:
        source=stage/name
        if source.is_dir():shutil.copytree(source,dest/name,dirs_exist_ok=True)
        elif source.is_file():shutil.copy2(source,dest/name)
    total=sum(p.stat().st_size for p in stage.rglob('*') if p.is_file() and not p.is_symlink())
    (dest/'failure.json').write_text(json.dumps({'error_type':type(error).__name__,'error':str(error),'removed_owned_snapshot_bytes':total,'retained_diagnostics':str(dest)},indent=2))
    shutil.rmtree(stage)
    return str(dest)
