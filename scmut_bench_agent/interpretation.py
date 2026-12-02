"""One real model turn composes validated evidence paragraphs for a frozen report.

The model selects/organizes computed scientific statements, never supplies numbers
or executable prose. Complete tool inputs/outputs and paragraph choices are saved.
"""
import copy,hashlib,json,math,os,signal,subprocess,sys,time,uuid
from pathlib import Path
from datetime import datetime,timezone
from .analysis_tools import spec
from .report_view import panel_key

SECTIONS=('variant_counts','performance','concordance','reference_sensitivity')
def digest(out):return hashlib.sha256((Path(out)/'benchmark/results.json').read_bytes()).hexdigest()
def dump(p,x):p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(x,indent=2));tmp.replace(p)
def scientific_hashes(out):
 out=Path(out);paths=list(out.rglob('*.tsv'))+list(out.rglob('*.png'))+list(out.rglob('*.pdf'))+[out/'benchmark/results.json',out/'benchmark/config.json',out/'pipeline_config.json']
 return {str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if 'provenance' not in p.relative_to(out).parts}
def catalog(out):
 from .scoped_tools import UnifiedTools
 from .summary import build
 out=Path(out);u=UnifiedTools(out,out.parent/('evidence_'+out.name));scope=json.loads((out/'scope_manifest.json').read_text())['scope'];u.backend.call('select_scope',{k:v for k,v in scope.items() if not(u.kind=='pool' and k=='cell_types' and v==[])});base=build(u.backend,u.kind);data=json.loads((out/'benchmark/results.json').read_text());panels={};facts={}
 def key(sec,ct=None,ref=''):return panel_key(sec,ct or ('Smart-seq2' if u.kind=='smartseq' else 'Pool'),ref)
 def add(k,text,values,source):
  fid='E'+str(len(facts)+1);facts[fid]={'id':fid,'panel':k,'text':text,'values':values,'source':source};panels.setdefault(k,[]).append(fid)
 for f in base['facts']:
  if f['section'] not in SECTIONS:continue
  ct=f['values'].get('stratum',f['values'].get('cell_type'));ref=f['values'].get('reference','') if f['section']=='performance' else ''
  text=f['text'].replace('has the highest mean eligible SNV record count','has a mean eligible SNV record count') if f['section']=='variant_counts' and len(u.scope['callers'])==1 else f['text']
  add(key(f['section'],ct,ref),text,f['values'],f['evidence_ids'])
 # Descriptive differences and patient contributions from actual existing means.
 q=base['inputs'][0]['result'];summaries=q.get('summary',q.get('summaries',[]));groups={}
 for s in summaries:groups.setdefault((s.get('cell_type'),s.get('reference',u.labels.get(s.get('reference_id'),s.get('reference_id')))),[]).append(s)
 for (ct,ref),ss in groups.items():
  k=key('performance',ct,ref);valid=[s for s in ss if all(s.get(m) is not None for m in ['precision','recall','f1'])]
  checks=q['ranking_checks'];comparable=any(c['ranking_applicable'] for c in checks if c.get('cell_type')==ct and c.get('reference',u.labels.get(c.get('reference_id')))==ref)
  if len(valid)>=2 and comparable:
   from .scientific_facts import metric_ranks
   raw=q.get('per_sample',q.get('per_patient',[]))
   for m in ['precision','recall','f1']:
    pop=lambda c,metric:{(r['sample'],r.get('unit')) for r in raw if r['caller']==c and r.get(metric) is not None and u.labels.get(r.get('reference_id'),r.get('reference_id'))==ref and r.get('cell_type')==ct}
    ranking=metric_ranks(valid,m,pop)
    if ranking['applicable']:
     text=ref+' mean '+m.capitalize()+' ranks: '+ '; '.join(r['caller']+' '+format(r['value'],'.3f')+' (rank '+str(r['rank'])+')' for r in ranking['rows'])+'.'
     add(k,text,{'metric':m,'metric_ranks':ranking},[q['evidence_id']])
  if len(valid)==1:
   v=valid[0];add(k,f"Within this selected population, {v['caller']} has mean Precision {v['precision']:.3f}, Recall {v['recall']:.3f} and F1 {v['f1']:.3f}.",{'row':v},[q['evidence_id']])
  if len(valid)>=2 and comparable:
   a=max(valid,key=lambda x:x['precision']);b=max(valid,key=lambda x:x['recall'])
   if a['caller']!=b['caller']:
    text=f"Under {ref}, {a['caller']} has Precision {a['precision']:.3f} and Recall {a['recall']:.3f}; {b['caller']} has Precision {b['precision']:.3f} and Recall {b['recall']:.3f}. The latter has {100*(b['recall']-a['recall']):+.1f} percentage points of Recall and {100*(b['precision']-a['precision']):+.1f} percentage points of Precision relative to {a['caller']}."
    add(k,text,{'precision_focus':a,'recall_focus':b},[q['evidence_id']])
   ordered=sorted(valid,key=lambda s:(-s['f1'],s['caller']));a,b=ordered[:2]
   add(k,f"{a['caller']} and {b['caller']} have mean F1 {a['f1']:.3f} and {b['f1']:.3f}, a numerical difference of {100*(a['f1']-b['f1']):.1f} percentage points. These are descriptive comparisons within the selected population.",{'rows':[a,b],'difference_pp':100*(a['f1']-b['f1'])},[q['evidence_id']])
  patient_rows=data['per_patient'] if u.kind=='smartseq' else data['per_sample'];spreads=[]
  for caller in u.scope['callers']:
   pp=[r for r in patient_rows if r['caller']==caller and u.labels.get(r['reference_id'],r['reference_id'])==ref and (u.kind=='smartseq' or r.get('cell_type')==ct) and r.get('f1') is not None]
   if len(pp)>=2:
    lo=min(pp,key=lambda r:r['f1']);hi=max(pp,key=lambda r:r['f1']);spreads.append((hi['f1']-lo['f1'],caller,lo,hi,len(pp)))
  if spreads:
   delta,caller,lo,hi,n=max(spreads,key=lambda x:(x[0],x[1]))
   add(k,f"Across {n} selected patients, {caller} ranges from F1 {lo['f1']:.3f} in {lo['sample']} to {hi['f1']:.3f} in {hi['sample']} ({100*delta:.1f} percentage points). Patient-level values are retained alongside the cohort mean.",{'low':lo,'high':hi,'n':n,'range_pp':100*delta},[q['evidence_id']])
 # Drop non-applicable reference/concordance panels rather than request empty prose.
 applicable_refs=bool(data.get('reference_sensitivity'));multiple=len(u.scope['callers'])>=2
 panels={k:ids for k,ids in panels.items() if not(k.startswith('reference_sensitivity|') and not applicable_refs) and not(k.startswith('concordance|') and not multiple)}
 return {'source_sha256':digest(out),'scope':copy.deepcopy(scope),'level':u.kind,'panels':panels,'facts':facts,'tool_evidence':base['inputs'],'scientific_hashes':scientific_hashes(out)}

def validate(choice,cat):
 if not isinstance(choice,dict) or set(choice)!=set(cat['panels']):raise ValueError('Include exactly the applicable panel IDs')
 for key,paragraphs in choice.items():
  if not isinstance(paragraphs,list) or not 1<=len(paragraphs)<=3:raise ValueError('Choose one to three evidence paragraphs per panel')
  used=[]
  for ids in paragraphs:
   if not isinstance(ids,list) or not 1<=len(ids)<=3 or any(fid not in cat['panels'][key] for fid in ids):raise ValueError('Unknown, unsupported or wrong-panel evidence')
   used+=ids
  if len(used)!=len(set(used)):raise ValueError('Do not repeat facts within a panel')
 return choice

def worker(out,attempt,model,effort):
 from .api_agent import APITransport
 out=Path(out)
 from . import __version__
 dump(attempt/'worker_runtime.json',{'python':sys.executable,'prefix':sys.prefix,'module':__file__,'version':__version__,'isolated':bool(sys.flags.isolated),'API_key_present':any(bool(os.environ.get(k)) for k in ['SCMUT_API_KEY','DEEPSEEK_API_KEY','OPENAI_API_KEY','API_KEY'])})
 cat=catalog(out);dump(attempt/'evidence.json',cat)
 transport=APITransport(model=model or None,effort=os.environ.get('SCMUT_API_REASONING_EFFORT') or None)
 props={k:{'type':'array','items':{'type':'array','items':{'type':'string'}}} for k in cat['panels']}
 definitions=[spec('get_report_evidence','Read frozen scientific facts and valid panel IDs.'),spec('submit_interpretation','Select ordered fact-ID paragraphs for every panel; no invented text/numbers.',props,list(props))]
 messages=[{'role':'system','content':'Compose report interpretations from registered evidence only. Call get_report_evidence then submit_interpretation. Balance tradeoffs, patient variation and reference stability. Use only supplied IDs. No shell or code.'},{'role':'user','content':'Generate interpretations for all panels in this frozen report.'}];choice=None;calls=[]
 start=time.monotonic()
 try:
  for step in range(6):
   m=transport.complete(messages,definitions);tc=m.get('tool_calls',[])
   if not tc:
    messages.append({k:v for k,v in m.items() if k in ['role','content','reasoning_content']});messages.append({'role':'user','content':'Text alone cannot be accepted. Call submit_interpretation with validated panel fact IDs from the evidence already returned.'});continue
   messages.append({'role':'assistant','content':m.get('content'),'tool_calls':tc,**({'reasoning_content':m['reasoning_content']} if m.get('reasoning_content') is not None else {})})
   for c in tc:
    name=c['function']['name'];args=json.loads(c['function']['arguments'])
    try:
     if name=='get_report_evidence' and args=={}:result=cat
     elif name=='submit_interpretation':choice=copy.deepcopy(validate(args,cat));result={'validated':True}
     else:raise ValueError('Invalid interpretation tool')
    except ValueError as exc:result={'validated':False,'error':str(exc),'allowed_fact_ids_by_panel':cat['panels'],'action':'Correct the IDs for each panel and resubmit; do not reuse IDs from other panels.'}
    calls.append({'tool':name,'arguments':args,'result':result});messages.append({'role':'tool','tool_call_id':c['id'],'content':json.dumps(result)})
   if choice is not None:break
  if choice is None:raise ValueError('No validated interpretation')
 finally:
  dump(attempt/'tool_calls.json',calls);dump(attempt/'api_requests.json',transport.requests)
 dump(attempt/'response.json',{'source_sha256':cat['source_sha256'],'scope':cat['scope'],'catalog':cat,'selection':choice,'model':transport.model,'backend':'openai-compatible','generated_at':datetime.now(timezone.utc).isoformat(),'model_turn_s':time.monotonic()-start})

def validated_paragraphs(out):
 out=Path(out);bundle=json.loads((out/'provenance/interpretation.json').read_text());cat=bundle['catalog'];validate(bundle['selection'],cat)
 manifest=json.loads((out/'scope_manifest.json').read_text())
 if cat['level']=='celltype' and any(k.split('|')[1] not in manifest['scope']['cell_types'] for k in bundle['selection']):raise ValueError('Interpretation cell-type panel attribution mismatch')
 if digest(out)!=bundle['source_sha256'] or manifest['scope']!=bundle['scope'] or scientific_hashes(out)!=cat['scientific_hashes']:raise ValueError('Interpretation evidence or selection changed')
 return {k:[' '.join(cat['facts'][fid]['text'] for fid in ids) for ids in paragraphs] for k,paragraphs in bundle['selection'].items()}

def generate(out,model=None,effort='medium',timeout=100,progress=None):
 out=Path(out).resolve();before=scientific_hashes(out)
 if progress:progress('Generating AI interpretations')
 attempt=out/'provenance/interpretation_attempts'/uuid.uuid4().hex[:12];attempt.mkdir(parents=True);start=time.monotonic()
 old_bundle=(out/'provenance/interpretation.json').read_bytes() if (out/'provenance/interpretation.json').exists() else None
 status={'status':'unavailable','generated_at':datetime.now(timezone.utc).isoformat(),'model':model,'attempt':str(attempt.relative_to(out))}
 status['worker_python']=sys.executable
 status['worker_isolated']=True
 command=[sys.executable,'-I','-m','scmut_bench_agent.interpretation','--worker',str(out),str(attempt),model or '',effort or 'medium']
 try:
  with (attempt/'worker.log').open('w') as log:
   p=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
   try:code=p.wait(timeout=timeout)
   except subprocess.TimeoutExpired:
    os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=10);raise RuntimeError('AI interpretation timed out; retry without recalculation')
  if code:
   lines=(attempt/'worker.log').read_text(errors='replace').strip().splitlines()
   raise RuntimeError('AI interpretation model failed: '+(lines[-1][:500] if lines else 'unknown worker failure'))
  if progress:progress('Validating AI interpretations')
  bundle=json.loads((attempt/'response.json').read_text());validate(bundle['selection'],bundle['catalog'])
  if bundle['source_sha256']!=digest(out) or bundle['scope']!=json.loads((out/'scope_manifest.json').read_text())['scope'] or bundle['catalog']['scientific_hashes']!=before:raise ValueError('Worker evidence changed')
  dump(out/'provenance/interpretation.json',bundle);validated_paragraphs(out);status.update(status='complete',model=bundle['model'],generated_at=bundle['generated_at'])
 except Exception as exc:
  if old_bundle is not None:
   tmp=out/'provenance/interpretation.json.tmp';tmp.write_bytes(old_bundle);tmp.replace(out/'provenance/interpretation.json')
  elif (out/'provenance/interpretation.json').exists():(out/'provenance/interpretation.json').unlink()
  status['error']=str(exc)
  # A failed retry must preserve a previously usable interpretation.
  prior=out/'provenance/interpretation.json'
  if prior.exists():
   try:validated_paragraphs(out);status.update(status='complete',retry_error=str(exc))
   except (ValueError,OSError,KeyError):pass
 status['seconds']=time.monotonic()-start
 if scientific_hashes(out)!=before:raise ValueError('Scientific files changed during interpretation; refusing report update')
 dump(out/'provenance/interpretation_status.json',status)
 if progress:progress('Building HTML report')
 from .report_view import rerender
 from .report_view import archives
 rerender(out)
 if progress:progress('Packaging results')
 archives(out)
 return status

if __name__=='__main__':
 if len(sys.argv)==6 and sys.argv[1]=='--worker':worker(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4] or None,sys.argv[5])
 else:raise SystemExit('Internal interpretation worker only')
