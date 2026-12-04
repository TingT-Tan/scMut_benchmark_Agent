"""Explicit metadata graph → private snapshots → unchanged rc3 validators."""
import copy,csv,gzip,hashlib,json,os,uuid
from collections import Counter
from pathlib import Path
from .safety import SafeFS,BoundaryError,within

PIPE_KEYS={'evaluation','output','sample_beds','reference_labels','rscript','smartseq'}
EVAL_KEYS={'manifest','truth_manifest','backend','fasta','sdf','bed','filter','max_steps','variation_threshold','description','evaluation_mode','backend_memory','backend_threads','backend_timeout'}

def dump(path,value):
    Path(path).parent.mkdir(parents=True,exist_ok=True);Path(path).write_text(json.dumps(value,indent=2,allow_nan=False))

def tsv(path,rows):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    with Path(path).open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),delimiter='\t');w.writeheader();w.writerows(rows)

class Snapshot:
    def __init__(self,fs,work,session,limit):
        self.fs=fs;self.work=Path(work);self.session=Path(session);self.root=self.session/'staging'/uuid.uuid4().hex
        self.root.mkdir(parents=True,mode=0o700);self.budget=[limit];self.records=[];self.mapping={};self.binds=[];self.reference_map={};self.settings={}
    def reference(self,source,key):
        from .runtime import reference_record
        source=self.reference_path(source);target='/references/'+self.root.name+'/'+('genome.sdf' if key=='sdf' else 'genome.fa')
        if key=='sdf':
            with self.fs.open(source,directory=True):pass
            for file,kind in self.fs.walk(source,max_files=10000,max_depth=30):
                if kind!='file':raise BoundaryError('Symlinked SDF components are forbidden')
                record=reference_record(self.fs,file,self.settings);record={**record,'reference_root':str(source)};self.records.append(record)
            self.binds.append([str(source),target]);self.reference_map[str(source)]=target
        else:
            for file,dest in [(source,target),(Path(str(source)+'.fai'),target+'.fai')]:
                record=reference_record(self.fs,file,self.settings);self.records.append(record);self.binds.append([str(file),dest]);self.reference_map[str(file)]=dest
        dump(self.root/'input_records.json',self.records)
        return str(source)
    def reference_path(self,source):
        try:
            return within(self.work,source)
        except BoundaryError:
            root=self.settings.get('reference_root')
            if not root:raise
            p=within(root,source)
            # External authority is only for the fixed genome assets, never VCFs.
            if p not in (Path(root)/'genome.fa',Path(root)/'genome.sdf'):
                raise BoundaryError('External reference must use genome.fa and genome.sdf')
            return p
    def path(self,value,parent):return within(self.work,Path(parent)/value if not Path(value).is_absolute() else value)
    def file(self,p):
        p=within(self.work,p)
        if str(p) not in self.mapping:
            dest=self.root/'files'/str(len(self.mapping))/p.name
            record=self.fs.copy(p,dest,self.budget);self.mapping[str(p)]=str(dest);self.records.append(record);dump(self.root/'input_records.json',self.records)
        return self.mapping[str(p)]
    def directory(self,p):
        p=within(self.work,p)
        if str(p) in self.mapping:return self.mapping[str(p)]
        dest=self.root/'directories'/str(len(self.mapping));dest.mkdir(parents=True)
        self.mapping[str(p)]=str(dest)
        for source,kind in self.fs.walk(p,max_files=10000,max_depth=30):
            if kind!='file':raise BoundaryError('Symlinked SDF/result assets are not accepted')
            self.records.append(self.fs.copy(source,dest/source.relative_to(p),self.budget))
        return str(dest)
    def manifest(self,path,rows=None):
        p=within(self.work,path);rows=self.fs.table(p) if rows is None else rows
        for row in rows:
            for k in ('vcf','bed'):
                if row.get(k):row[k]=self.file(self.path(row[k],p.parent))
        return rows
    def convert(self,value):
        if isinstance(value,str) and value in self.reference_map:return self.reference_map[value]
        if isinstance(value,str) and value.startswith(str(self.session)+'/'):return '/job/'+str(Path(value).relative_to(self.session))
        if isinstance(value,list):return [self.convert(v) for v in value]
        if isinstance(value,dict):return {k:self.convert(v) for k,v in value.items()}
        return value


def check_inputs(fs,work,session,settings,args):
    from .runtime import preflight
    preflight(settings,session)
    snap=Snapshot(fs,work,session,settings['snapshot_bytes']);snap.settings=settings;settings['_active_snapshot']=str(snap.root);config=args.get('config_path')
    if config:
        p=within(work,config);spec=fs.json(p)
        if set(spec)-PIPE_KEYS:raise ValueError('Unsupported pipeline fields; use an explicit rc3 config without historical audit/custom execution')
        evp=snap.path(spec['evaluation'],p.parent);ev=fs.json(evp);parent=evp.parent
    else:
        if not args.get('calls_manifest'):raise ValueError('A config or explicit calls manifest is required; VCF filenames are not a mapping')
        ev={'manifest':args['calls_manifest'],'truth_manifest':args.get('truth_manifest'),'fasta':args.get('fasta'),'sdf':args.get('sdf'),'backend':'rtg','filter':'PASS_or_dot','evaluation_mode':'record-alt','backend_memory':'1G','backend_threads':1,'backend_timeout':600}
        parent=Path(work);spec={'reference_labels':args.get('reference_labels',{}),'rscript':'Rscript'}
        if args.get('cells_manifest'):
            spec['smartseq']={'cells_manifest':args['cells_manifest'],'callers':args.get('callers',[]),'minimum_truth':10,'truth_basis':'reference','jaccard_weighting':'patient_equal','workers':2,'missing_policy':'stop','max_cells':200}
        p=Path(work)/'explicit_metadata'
    if set(ev)-EVAL_KEYS:raise ValueError('Unknown/unsafe evaluation fields; attachments or custom R/audit execution are not exposed')
    if ev.get('backend','rtg')!='rtg' or ev.get('evaluation_mode','record-alt')!='record-alt':raise ValueError('This web slice uses the existing RTG biallelic SNV record-ALT scope')
    call_path=snap.path(ev['manifest'],parent);truth_path=snap.path(ev['truth_manifest'],parent) if ev.get('truth_manifest') else None
    raw_calls=fs.table(call_path);raw_truths=fs.table(truth_path) if truth_path else []
    raw_calls,raw_truths,selection=select_inputs(raw_calls,raw_truths,args,spec.get('reference_labels',{}))
    calls=snap.manifest(call_path,raw_calls);truths=snap.manifest(truth_path,raw_truths) if truth_path else []
    if not calls:raise ValueError('Calls manifest is empty')
    kinds={(r.get('platform'),r.get('level')) for r in calls}
    if len(kinds)!=1:raise ValueError('Explicit homogeneous platform/level metadata is required')
    platform,level=next(iter(kinds))
    if (platform,level) not in {('10x','pool'),('10x','celltype'),('Smart-seq2','cell')}:raise ValueError('Declare 10x/pool, 10x/celltype or Smart-seq2/cell in the manifest; do not infer from filenames')
    patients=sorted({r['sample'] for r in calls});expected=args.get('expected_patients')
    if expected is not None and (type(expected) is not int or expected!=len(patients)):raise ValueError(f'Expected {expected} patients but manifest declares {len(patients)}: clarify the intended inputs')
    declared=args.get('expected_level')
    if declared and declared!=level:raise ValueError('Requested analysis level conflicts with manifest metadata')
    if not truths and args.get('analysis_mode')!='concordance':raise ValueError('Reference VCF mapping is missing. Supply it or explicitly request concordance-only analysis')
    if not truths and level!='pool':raise ValueError('This first web slice requires references for cell-type/Smart-seq2; no automatic fallback')
    if truths and args.get('analysis_mode')=='concordance':raise ValueError('The selected config contains truth sets. Clarify whether to retain that benchmark scope; the web does not silently drop references')
    # Do not accept missing caller coverage silently.
    callers=sorted({r['caller'] for r in calls});groups={}
    for row in calls:groups.setdefault((row['sample'],row.get('cell_type') if level=='celltype' else row.get('cell',row.get('unit',row['sample']))),set()).add(row['caller'])
    if any(v!=set(callers) for v in groups.values()):raise ValueError('Caller coverage differs between declared evaluation units; provide an explicitly reviewed complete subset/config')
    source_beds={k:v for k,v in spec.get('sample_beds',{}).items() if k in patients};beds={s:snap.file(snap.path(v,p.parent)) for s,v in source_beds.items()}
    if ev.get('bed'):ev['bed']=snap.file(snap.path(ev['bed'],parent))
    for row in calls+truths:
        if row['sample'] in beds:
            if row.get('bed') and row['bed']!=beds[row['sample']]:raise ValueError('Conflicting callable BED assignments')
            row['bed']=beds[row['sample']]
        if not row.get('bed') and not ev.get('bed') and level!='cell':raise ValueError('Callable BED missing for '+row['sample'])
    if truths:
        if {r['sample'] for r in truths}!=set(patients):raise ValueError('Reference manifest contains unmatched or missing patients')
        refs={r['reference_id'] for r in truths}
        for patient in patients:
            if {r['reference_id'] for r in truths if r['sample']==patient}!=refs:raise ValueError('Missing patient-matched reference set for '+patient)
    for key in ('fasta','sdf'):
        if not ev.get(key):
            if not settings.get('reference_root'):raise ValueError('Explicit FASTA and SDF are required')
            ev[key]=str(Path(settings['reference_root'])/('genome.fa' if key=='fasta' else 'genome.sdf'))
        progress=settings.get('_progress',lambda *a:None);progress('Checking read-only reference '+key)
        source=Path(parent)/ev[key] if not Path(ev[key]).is_absolute() else Path(ev[key])
        root=settings.get('reference_root')
        if root and (settings.get('reference_override') or not ev.get(key)):
            source=Path(root)/('genome.fa' if key=='fasta' else 'genome.sdf')
        ev[key]=snap.reference(source,key)
    host=snap.root/'host';host.mkdir();tsv(host/'calls.tsv',calls);tsv(host/'truths.tsv',truths) if truths else None
    ev['manifest']=str(host/'calls.tsv');ev['truth_manifest']=str(host/'truths.tsv') if truths else None;spec.pop('sample_beds',None)
    spec['evaluation']=str(host/'evaluation.json');spec['output']=str(snap.root/'not_executed');spec['rscript']='Rscript'
    if level=='cell':
        if 'smartseq' not in spec:raise ValueError('Smart-seq2 needs explicit cell/patient/WES mapping and aggregation policy')
        policy=spec['smartseq']
        if policy.get('truth_basis')!='reference' or policy.get('jaccard_weighting')!='patient_equal' or policy.get('missing_policy')!='stop':raise ValueError('Use the confirmed reference-side/patient-equal/missing-stop Smart policy')
        cells=fs.table(snap.path(policy['cells_manifest'],p.parent))
        for row in cells:row['bed']=snap.file(snap.path(row['bed'],snap.path(policy['cells_manifest'],p.parent).parent))
        tsv(host/'cells.tsv',cells);policy['cells_manifest']=str(host/'cells.tsv')
    dump(host/'evaluation.json',ev);dump(host/'config.json',spec)
    from ..inputs import load_config,vcf_samples
    cfg=load_config(host/'evaluation.json')
    for row in cfg['calls']+cfg['truths']:
        names=vcf_samples(row['vcf']);selected=row.get('vcf_sample') or row['sample']
        if names and (len(names)!=1 or selected not in names):raise ValueError('VCF sample header conflicts with mapping or requires an explicit alias: '+row['sample'])
    from ..engine import Engine
    inspections=[]
    if level=='cell':
        from ..smartseq_inputs import load
        _,cfg,cells,missing=load(host/'config.json');assert not missing
        for c in cells:
            sub=copy.deepcopy(cfg);sub['calls']=[r for r in sub['calls'] if r['unit']==c['cell']];sub['truths']=[{**r,'bed':c['bed']} for r in sub['truths'] if r['sample']==c['sample']];inspections.append((c['cell'],sub))
    elif level=='celltype':
        from ..celltype import validate
        validate(cfg)
        for ct in sorted({r['cell_type'] for r in cfg['calls']}):
            sub=copy.deepcopy(cfg);sub['calls']=[r for r in sub['calls'] if r['cell_type']==ct];inspections.append((ct,sub))
    else:inspections=[('pool',cfg)]
    findings=[]
    for index,sub in inspections:
        dest=Path(session)/'checks'/snap.root.name/index
        from .runtime import inspect_container
        settings.get('_progress',lambda *a:None)('Container input inspection: '+index)
        findings.extend(inspect_container(sub,dest,snap,settings))
    errors=[f for f in findings if f['severity']=='error']
    if errors:
        from .runtime import CheckFailure
        raise CheckFailure(errors,str(Path(session)/'checks'/snap.root.name))
    # Write container-facing config/manifests: all input references are private snapshots.
    container=snap.root/'container';container.mkdir()
    cev=snap.convert(ev);cspec=snap.convert(spec)
    for name,rows in [('calls',calls),('truths',truths)]:
        if rows:tsv(container/(name+'.tsv'),snap.convert(rows))
    cev['manifest']='/job/'+str((container/'calls.tsv').relative_to(session));cev['truth_manifest']='/job/'+str((container/'truths.tsv').relative_to(session)) if truths else None
    if level=='cell':
        tsv(container/'cells.tsv',snap.convert(cells));cspec['smartseq']['cells_manifest']='/job/'+str((container/'cells.tsv').relative_to(session))
    cspec['evaluation']='/job/'+str((container/'evaluation.json').relative_to(session));dump(container/'evaluation.json',cev);dump(container/'config.json',cspec)
    tasks=sum(sum(t['sample']==c['sample'] for t in truths) for c in calls)
    summary={'requested_input_selection':selection,'patients':patients,'patient_count':len(patients),'callers':callers,'caller_count':len(callers),'platform':platform,'level':level,'units':len(groups),'reference_sets':sorted({r['reference_id'] for r in truths}),'beds':sorted({r.get('bed') or ev.get('bed') for r in calls}),'RTG_tasks':tasks,'variant_scope':'biallelic SNV record-ALT','findings':dict(Counter(f['severity']+':'+f['code'] for f in findings))}
    dump(snap.root/'input_records.json',snap.records);dump(snap.root/'check_summary.json',summary)
    return {'kind':'benchmark','snapshot':str(snap.root),'container_config':str(container/'config.json'),'summary':summary,'records':snap.records,'reference_binds':snap.binds}


def snapshot_result(fs,work,session,settings,path):
    source=within(work,path);snap=Snapshot(fs,work,session,settings['snapshot_bytes']);dest=snap.root/'result';dest.mkdir()
    # Only cached report resources; never follow embedded original-input paths.
    roots=['tables','figures','provenance','cell_types'];top=['report.html','pipeline_config.json','pipeline_outcome.json','benchmark/config.json','benchmark/results.json','benchmark/findings.json','benchmark/plan.json']
    for name in top:
        p=source/name
        if fs.is_file(p):snap.records.append(fs.copy(p,dest/name,snap.budget))
    for name in roots:
        p=source/name
        if not fs.is_dir(p):continue
        for f,kind in fs.walk(p,max_files=settings['max_files'],max_depth=20):
            if kind!='file':raise ValueError('Symlinked result assets are blocked')
            if any(x in ['analyses','cells'] for x in f.relative_to(source).parts):continue
            if f.suffix.lower() in ('.json','.tsv','.csv','.txt','.log','.r','.png','.pdf','.html'):snap.records.append(fs.copy(f,dest/f.relative_to(source),snap.budget))
    # rc3 copy2 preserves modes. Cache assets must yield writable destination
    # copies; the cache itself is mounted read-only in the container.
    for asset in dest.rglob('*'):
        if asset.is_file():asset.chmod(0o600)
    check_report_html(dest/'report.html')
    from ..saved_report import level
    kind=level(dest);data=json.loads((dest/'benchmark/results.json').read_text());cfg=json.loads((dest/'benchmark/config.json').read_text())
    if any(r.get('evaluation_mode','record-alt')!='record-alt' for r in data['per_sample']):raise ValueError('Saved result variant mode is unsupported')
    rows=data['per_sample'];summary={'patients':sorted({r['sample'] for r in rows}),'patient_count':len({r['sample'] for r in rows}),'callers':sorted({r['caller'] for r in rows}),'level':{'smartseq':'cell','pool':'pool','celltype':'celltype'}[kind],'platform':cfg['calls'][0]['platform'],'reference_sets':sorted({r['reference_id'] for r in rows if r.get('reference_id')}),'RTG_tasks':0,'reuse_reason':'Explicit completed run selected; reuse its exact saved evaluation scope, not filename-based cache matching','beds':sorted({r.get('bed') or cfg.get('bed') or 'Recorded per-unit mapping' for r in cfg['calls']}),'variant_scope':'biallelic SNV record-ALT'}
    return {'kind':'reuse','snapshot':str(snap.root),'result':str(dest),'summary':summary,'records':snap.records}


def check_report_html(path):
    """Reject executable/network-active cached HTML; do not rewrite rc3 markup."""
    from html.parser import HTMLParser
    from urllib.parse import urlsplit
    from ..brand import DATA_URI
    class Check(HTMLParser):
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag in ('script','iframe','object','embed','form','base','svg'):raise ValueError('Cached report contains unsupported active HTML')
            if any(k.lower().startswith('on') for k in a):raise ValueError('Cached report event handlers are not allowed')
            if tag=='meta' and a.get('http-equiv','').lower()=='refresh':raise ValueError('Cached report navigation is not allowed')
            if tag=='img' and not a.get('src','').startswith('data:image/png;base64,') and a.get('src')!=DATA_URI:raise ValueError('Cached reports accept embedded PNGs and the exact fixed scMut brand image only')
            if tag=='a':
                href=a.get('href','');u=urlsplit(href)
                if u.scheme or u.netloc or (href.startswith('/') and href!='/') or '..' in Path(u.path).parts:raise ValueError('Only report-local download/navigation links are accepted')
    Check().feed(Path(path).read_text())


def select_inputs(calls,truths,args,labels):
    """Explicit selectors on declared metadata only, before any VCF snapshot."""
    def resolve(values,population,aliases=None):
        if values is None:return set(population)
        if not isinstance(values,list) or not values:raise ValueError('Provide a nonempty explicit input selection')
        chosen=set()
        for value in values:
            if not isinstance(value,str):raise ValueError('Input selectors must be strings')
            matches={p for p in population if value.casefold()==p.casefold() or value.casefold() in (aliases or {}).get(p,set())}
            if len(matches)!=1:raise ValueError('Unknown or ambiguous input selector: '+value+'; available: '+', '.join(sorted(population)))
            chosen.update(matches)
        return chosen
    if any(r.get('level')!='pool' for r in calls):
        if any(k in args for k in ['samples','references']):raise ValueError('Fresh input subset selectors are limited to pooled inputs')
        return calls,truths,{'scope':'Original non-pooled manifest; existing policies retained'}
    patients={r['sample'] for r in calls};tools={r['caller'] for r in calls};refs={r['reference_id'] for r in truths}
    selected=resolve(args.get('samples'),patients,{p:{p.split('_',1)[0].casefold()} for p in patients})
    callers=resolve(args.get('callers'),tools)
    references=resolve(args.get('references'),refs,{p:{labels.get(p,p).casefold()} for p in refs})
    if any(k in args for k in ['samples','callers','references']) and any(r.get('level')!='pool' for r in calls):raise ValueError('Fresh input subset selection in this release is limited to pooled inputs')
    cc=[r for r in calls if r['sample'] in selected and r['caller'] in callers]
    tt=[r for r in truths if r['sample'] in selected and r['reference_id'] in references]
    if any(sum(r['sample']==p and r['caller']==c for r in cc)!=1 for p in selected for c in callers):raise ValueError('Missing or duplicate selected patient-caller input mapping')
    if any(sum(r['sample']==p and r['reference_id']==ref for r in tt)!=1 for p in selected for ref in references):raise ValueError('Missing or duplicate selected patient-reference mapping')
    return cc,tt,{'samples':sorted(selected),'callers':sorted(callers),'references':sorted(references)}
