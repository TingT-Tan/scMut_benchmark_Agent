"""Descriptor-relative, no-symlink data access; trusted private output storage."""
import csv,hashlib,io,json,os,stat
from pathlib import Path

class BoundaryError(ValueError):pass

class SafeFS:
    def __init__(self,roots):
        self.roots=[Path(os.path.abspath(p)) for p in roots]
        if not self.roots or any(p==Path('/') for p in self.roots):raise BoundaryError('Configure explicit data roots, never /')
        for root in self.roots:
            with self.open(root,directory=True):pass
    def root_for(self,path):
        p=Path(path)
        if '..' in p.parts:raise BoundaryError('Parent traversal is not allowed')
        if not p.is_absolute():raise BoundaryError('An absolute server path is required')
        if any(x in {'.codex','.aws','.ssh','.git','auth.json','credentials.json','.env'} for x in p.parts):raise BoundaryError('Credential/system metadata is not an input dataset')
        p=Path(os.path.abspath(p));roots=[r for r in self.roots if p==r or r in p.parents]
        if not roots:raise BoundaryError('Path is outside configured data roots')
        return max(roots,key=lambda x:len(x.parts)),p
    def open(self,path,directory=False):
        _,p=self.root_for(path)
        # Walk from / so even a symlink in a configured root's ancestors is denied.
        fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
        try:
            for i,part in enumerate(p.parts[1:]):
                last=i==len(p.parts)-2
                flags=os.O_RDONLY|os.O_NOFOLLOW
                if not last or directory:flags|=os.O_DIRECTORY
                nxt=os.open(part,flags,dir_fd=fd);os.close(fd);fd=nxt
            info=os.fstat(fd)
            if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):raise BoundaryError('Only regular files/directories are allowed')
            return os.fdopen(fd,'rb') if not directory else Directory(fd)
        except Exception as exc:
            os.close(fd)
            if isinstance(exc,BoundaryError):raise
            raise BoundaryError('Missing, inaccessible or symlinked path: '+str(p)) from None
    def read(self,path,limit=2_000_000):
        with self.open(path) as f:
            b=f.read(limit+1)
            if len(b)>limit:raise BoundaryError('Metadata file exceeds size limit')
            return b
    def json(self,path):return json.loads(self.read(path).decode())
    def table(self,path):return list(csv.DictReader(io.StringIO(self.read(path).decode()),delimiter='\t'))
    def is_file(self,path):
        try:
            with self.open(path):return True
        except BoundaryError:return False
    def is_dir(self,path):
        try:
            with self.open(path,directory=True):return True
        except BoundaryError:return False
    def walk(self,path,max_files=2000,max_depth=8):
        _,base=self.root_for(path);count=0;stack=[(base,0)]
        while stack:
            current,depth=stack.pop()
            with self.open(current,directory=True) as d:
                for name in sorted(os.listdir(d.fd)):
                    info=os.stat(name,dir_fd=d.fd,follow_symlinks=False);p=current/name
                    if stat.S_ISLNK(info.st_mode):yield p,'blocked_symlink';continue
                    if stat.S_ISDIR(info.st_mode):
                        if depth<max_depth and name not in ('.git','__pycache__','analysis_sessions','chat_sessions','backend'):stack.append((p,depth+1))
                    elif stat.S_ISREG(info.st_mode):
                        count+=1
                        if count>max_files:raise BoundaryError('Discovery file limit exceeded; choose a narrower working directory')
                        yield p,'file'
    def copy(self,source,destination,budget):
        # Destination is application-owned, never supplied by the model/user.
        destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
        digest=hashlib.sha256();size=0
        with self.open(source) as f, destination.open('xb') as out:
            while data:=f.read(1024*1024):
                size+=len(data);budget[0]-=len(data)
                if budget[0]<0:raise BoundaryError('Snapshot quota exceeded; administrator must raise the limit or select smaller data')
                out.write(data);digest.update(data)
        destination.chmod(0o400)
        return {'source':str(source),'snapshot':str(destination),'sha256':digest.hexdigest(),'bytes':size}

class Directory:
    def __init__(self,fd):self.fd=fd
    def __enter__(self):return self
    def __exit__(self,*args):os.close(self.fd)

def within(work,path):
    p=Path(path)
    if not p.is_absolute():p=Path(work)/p
    if '..' in p.parts:
        # Resolve lexical relative paths only, then apply the selected-workspace boundary.
        p=Path(os.path.abspath(p))
    w=Path(work);p=Path(os.path.abspath(p))
    if p!=w and w not in p.parents:raise BoundaryError('Input leaves the selected working directory')
    return p
