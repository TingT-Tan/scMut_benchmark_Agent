"""Scientific report presentation only. Reads saved tables/figures; never evaluates or plots."""
import base64,json,html
from pathlib import Path
from .presentation import table
from .brand import logo,favicon

def panel_key(section,stratum,reference=''):return '|'.join((section,stratum,reference))
def read(p):
 import csv
 if not p.is_file():return []
 with p.open() as f:rows=list(csv.DictReader(f,delimiter='\t'))
 for row in rows:
  for k,v in row.items():
   if k in ('jaccard','mean_jaccard','mean_n','sd_n','mean_variant','sd_variant') or k.startswith('delta_'):
    try:row[k]=float(v) if v not in ('','NA','None') else None
    except (ValueError,TypeError):pass
 return rows
def render(out,u,data,manifest,strata):
 out=Path(out);esc=lambda v:html.escape(str(v));rows=data['per_sample'];pop=manifest['report_population'];labels=u.labels
 has_concordance=len(manifest['scope']['callers'])>=2 and any(r.get('jaccard') is not None and r['caller_a']!=r['caller_b'] for r in data.get('concordance',[]))
 has_references=bool(data.get('reference_sensitivity')) and len(manifest['scope']['references'])>=2
 cfg=json.loads((out/'benchmark/config.json').read_text());spec=json.loads((out/'pipeline_config.json').read_text())
 def fold(title,body):return '<details><summary>'+esc(title)+'</summary>'+body+'</details>'
 def tbl(rr,cols=None,headers=None):
  rr=[{k:(f'{v:.1f}' if k.startswith('delta_') and k.endswith('_pp') and isinstance(v,(int,float)) else f'{v:.0f}' if k in ('mean_n','mean_variant') and isinstance(v,(int,float)) else v) for k,v in r.items()} for r in rr]
  return table(rr,cols or (list(rr[0]) if rr else []),headers) if rr else '<p class="notice">No saved rows are available for this scope.</p>'
 def img(root,stem):
  p=root/'figures'/(stem+'.png')
  return '<figure><img alt="'+esc(stem)+'" src="data:image/png;base64,'+base64.b64encode(p.read_bytes()).decode()+'"></figure>' if p.is_file() else ''
 # Render only validated model choices bound to this exact result hash and scope.
 ai={};status={'status':'not_generated'};p=out/'provenance/interpretation_status.json'
 if p.exists():status=json.loads(p.read_text())
 if status.get('status')=='complete':
  from .interpretation import validated_paragraphs
  try:ai=validated_paragraphs(out)
  except (ValueError,OSError,KeyError):status={'status':'unavailable','error':'Evidence validation failed'}
 def interpretation(section,ct,ref=''):
  key=panel_key(section,ct,ref)
  paragraphs=ai.get(key)
  if paragraphs:return '<div class="interpretation" data-panel="'+esc(key)+'">'+''.join('<p>'+esc(t)+'</p>' for t in paragraphs)+'</div>'
  return '<p class="notice ai-unavailable" data-panel="'+esc(key)+'">AI interpretation unavailable.</p>'
 retry=manifest.get('retry_url','/')
 body='<header>'+logo()+'<div><span class="brand">scMut</span><h1>scMut Benchmark Results</h1></div></header>'
 body+='<nav>'+''.join('<a href="#'+k+'">'+v+'</a>' for k,v in [('overview','Overview'),('checks','Input checks'),('counts','Variant counts'),('performance','Performance'),('concordance','Concordance'),('references','Reference sensitivity'),('downloads','Downloads')] if (k!='concordance' or has_concordance) and (k!='references' or has_references))+'</nav>'
 body+='<section id="overview"><h2>Step 1. Analysis overview</h2><div class="cards">'+''.join('<div><strong>'+str(pop[k])+'</strong><span>'+v+'</span></div>' for k,v in [('patients','Sample count'),('callers','Caller count'),('references','Reference sets'),('comparisons','Number of comparisons')])+'</div>'
 beds={r.get('bed') for r in cfg['calls'] if r.get('bed')};beds.update(spec.get('sample_beds',{}).values())
 overview={'Sample count':pop['patients'],'Caller count':pop['callers'],'Platform':', '.join(sorted({r.get('platform','Unknown') for r in cfg['calls']})),'Analysis level':u.kind,'Variant scope':'Biallelic SNV record-ALT','Reference sets':', '.join(manifest['scope']['references']),'Evaluation regions':(str(len(beds))+' distinct callable BED files declared in the saved configuration; original boundary policy retained.') if beds else 'No evaluation-region declaration available in the retained configuration.','Selected samples':', '.join(manifest['scope'].get('samples',manifest['scope'].get('patients',[]))),'Number of comparisons':pop['comparisons']}
 body+=tbl([{'Field':k,'Value':v} for k,v in overview.items()])
 old=manifest['original_population'];body+='<p>Source population: '+str(old['patients'])+' patients and '+str(old['comparisons'])+' comparisons. Current report: '+str(pop['patients'])+' patients and '+str(pop['comparisons'])+' comparisons.</p>'
 if u.kind=='celltype':body+='<p>'+str(pop['cell_types'])+' cell types; '+str(pop['evaluation_units'])+' patient × cell-type units. Metrics are summarized across patients separately within each cell type.</p>'
 if u.kind=='smartseq':body+='<p>'+str(pop['evaluation_units'])+' evaluated cells. Cell metrics are averaged within patients first, followed by equally weighted patient means.</p>'
 body+=fold('Frozen selection',tbl([{'Field':k,'Values':', '.join(v) if isinstance(v,list) else str(v)} for k,v in manifest['scope'].items()]))+'</section>'
 body+='<section id="checks"><h2>Step 2. Input checks</h2><p>Input metadata and available checks are retained original benchmark records, filtered to the current report scope. No new input validation, normalization or VCF scan was performed for this report.</p>'
 checkrows=[]
 for ct,root,t in strata:
  for r in t['checks']:checkrows.append({**r,**({'Cell type':ct} if u.kind=='celltype' else {})})
 headers=['Sample','Caller or reference','Declared assembly','Contig naming','Normalization status','SNV records','Indel records','Multiallelic records','Unsupported records','Status']
 if u.kind=='celltype':headers.insert(1,'Cell type')
 if u.kind=='smartseq':
  body+='<p>Detailed scanner inventories were not retained for this run. The table shows saved configuration mappings with Unknown check fields, rather than newly performed input checks.</p>'
  headers.insert(1,'Cell')
  # Detailed original scanner inventories were not retained for this level.
  # Explicit config mappings are displayed with Unknown statuses, never Passed.
  for r in cfg['calls']:
   checkrows.append({'Sample':r['sample'],'Cell':r['unit'],'Caller or reference':r['caller'],'Declared assembly':'Unknown','Contig naming':'Unknown','Normalization status':'Unknown: detailed original inventory not retained','Status':'Unknown: mapping retained; detailed checks unavailable'})
  for r in cfg['truths']:
   checkrows.append({'Sample':r['sample'],'Cell':'Patient reference','Caller or reference':labels.get(r['reference_id'],r['reference_id']),'Declared assembly':'Unknown','Contig naming':'Unknown','Normalization status':'Unknown: detailed original inventory not retained','Status':'Unknown: mapping retained; detailed checks unavailable'})
 body+='<p>Count stage: original input records, before evaluation filtering. Unknown denotes missing evidence; review statuses are preserved.</p>'+fold('Complete input checks · '+str(len(checkrows))+' rows',tbl(checkrows,headers))
 body+='<p>Record FILTER policy: '+esc(cfg.get('filter','Unknown'))+'. Region selection uses the configured callable BED and the saved 0-based, half-open boundary rule. Header normalization provenance and actual normalization are distinct. Chromosome naming alone does not establish assembly. Sample aliases come from explicit manifest/header mappings.</p>'
 if u.kind=='smartseq':
  body+='<p>Performance summaries use '+esc('TP_truth + FN' if data['policy']['truth_basis']=='reference' else 'TP_call + FN')+' ≥ '+str(data['policy']['minimum_truth'])+'. All raw cell evaluations are retained; paired reference comparisons use common cells eligible at both endpoints.</p>'
  body+=fold('Cell eligibility and effective counts',tbl(read(out/'tables/eligibility_counts.tsv')))
 body+='</section><section id="results"><h2>Step 3. Results</h2><div id="counts"><h3>3.1 Variant counts</h3>'
 for ct,root,t in strata:
  body+='<h4>'+esc(ct)+'</h4>'+img(root,'variant_counts')
  if u.kind=='smartseq':body+='<p>Bars summarize patient means equally; error bars show their sample SD. Counts precede the performance truth-count threshold.</p>'
  body+=fold('Detailed variant counts',tbl(t['counts']))+interpretation('variant_counts',ct)
 body+='</div><div id="performance"><h3>3.2 Caller performance</h3>'
 for ct,root,t in strata:
  body+='<h4>'+esc(ct)+'</h4>'
  for i,ref in enumerate(sorted({r['reference_id'] for r in rows}),1):
   label=labels.get(ref,ref);ss=[r for r in t['summaries'] if r.get('reference_id',next((k for k,v in labels.items() if v==r.get('reference')),None))==ref]
   if not ss:continue
   stem='reference_'+str(i) if u.kind=='smartseq' else label
   body+='<h5>'+esc(label)+'</h5>'+img(root,stem+'_PR')+img(root,stem+'_F1')
   if u.kind=='smartseq':body+=img(root,stem+'_Recall')
   if u.kind=='smartseq':
    body+=tbl(ss,['caller','patients','evaluated_cells','included_cells','precision','recall','f1'],['Caller','Patients','Evaluated cells','Included cells','Precision','Recall','F1'])
    body+=fold('Defined patient counts',tbl(ss,['caller','precision_defined_patients','recall_defined_patients','f1_defined_patients']))
   else:body+=tbl(ss,['caller','N','precision','recall','f1'],['Caller','N patients','Precision','Recall','F1'])
   body+=interpretation('performance',ct,label)
   if u.kind=='smartseq':
    body+=fold('Patient-level performance',tbl([r for r in data['per_patient'] if r['reference_id']==ref]))
    clipped=read(root/'tables'/(stem+'_PR_outside_limits.tsv'))
    if clipped:body+='<p>'+str(len(clipped))+' patient–caller points fall outside the original fixed PR axes (0–0.8); all values remain in the tables.</p>'
  details=[r for r in rows if u.kind=='smartseq' or (r.get('cell_type') or 'Pool')==ct]
  body+=fold('Per-unit performance and separate TP_call / TP_truth',tbl(details,['sample','unit','caller','reference_id','tp_call','tp_truth','fp','fn','precision','recall','f1']))
  enabled=[p for p in (root/'figures').glob('*pairwise.png')]
  if enabled:body+=fold('Paired F1 comparison',''.join(img(root,p.stem) for p in enabled))
 body+='</div>'
 if has_concordance:
  body+='<div id="concordance"><h3>3.3 Caller concordance</h3>'
  for ct,root,t in strata:
   body+='<h4>'+esc(ct)+'</h4>'
   if t['means']:body+=img(root,'jaccard_mean')+fold('Jaccard and effective counts',tbl(t['means']))+interpretation('concordance',ct)
   else:body+='<p>No defined pairwise results in this cell-type scope.</p>'
  body+='</div>'
 if has_references:
  body+='<div id="references"><h3>3.4 Reference-set sensitivity</h3><p>Direction: '+esc(labels.get('WES_GATK_FreeBayes_shared','GATK+FreeBayes'))+' − '+esc(labels.get('WES_hap_PASS3','GATK-only'))+'; changes are in percentage points.</p>'
  for ct,root,t in strata:
   body+='<h4>'+esc(ct)+'</h4>'
   if t['sensitivity']:
    body+=img(root,'reference_F1_change' if u.kind=='smartseq' else 'reference_sensitivity')
    if u.kind!='smartseq':body+=img(root,'reference_ranks')
    body+=fold('Paired changes and ranking stability',tbl(t['sensitivity'])+tbl(read(root/'tables/per_sample_ranks.tsv')))+interpretation('reference_sensitivity',ct)
   else:body+='<p>No compatible paired reference results in this cell-type scope.</p>'
  body+='</div>'
 if not has_concordance:body+='<p class="notice">Caller concordance is not applicable: fewer than two callers or no defined off-diagonal pairs.</p>'
 if not has_references:body+='<p class="notice">Reference-set sensitivity is not applicable: two compatible paired references are required.</p>'
 body+='</section><section id="downloads"><h2>Step 4. Downloads and methods</h2><div class="downloads"><a download href="report.html">Complete HTML report</a><a download href="complete_results.zip">Complete analysis package</a><a download href="tables.zip">Data tables</a><a download href="figures.zip">Publication figures (PNG / PDF)</a></div>'
 def links(paths):return '<ul>'+''.join('<li><a download href="'+esc(str(p.relative_to(out)))+'">'+esc(str(p.relative_to(out)))+'</a></li>' for p in paths)+'</ul>'
 body+=fold('Supplementary outputs',fold('Data tables',links(sorted(out.rglob('*.tsv'))))+fold('Publication figures',links(sorted(out.rglob('*.png'))+sorted(out.rglob('*.pdf')))))
 if not ai:
  import shlex
  command='scmut interpret --report '+shlex.quote(str(out))+' --out '+shlex.quote(str(out)+'_ai_retry')+' --api-env "$HOME/.config/scmut/api.env" --yes'
  body+='<p class="notice">AI interpretation unavailable. The complete statistical report is available.</p><p>Retry AI interpretation in a terminal (API configuration required; no RTG or R rerun):</p><pre>'+esc(command)+'</pre>'
 if status.get('status')=='complete':body+=fold('Interpretation evidence and source','<p>Model: '+esc(status.get('model','Unknown'))+' · generated '+esc(status.get('generated_at','Unknown'))+'</p><a download href="provenance/interpretation.json">Structured interpretation and evidence</a>')
 methods='<p>Precision = TP_call / (TP_call + FP); Recall = TP_truth / (TP_truth + FN). Per-unit F1 retains the evaluated harmonic-mean and zero-denominator rules. Defined sample metrics are averaged arithmetically. F1 boxplots retain median-based caller ordering; summary tables retain means. Missing metrics are excluded and never filled with zero.</p><p>Smart-seq2 averages eligible cells within each patient, then weights patients equally; reference comparisons use common eligible cells. Jaccard averages defined sample pairs; for Smart-seq2 it first averages cells within patient, then weights patients equally. Both-empty sets remain undefined. Cell types are summarized separately.</p><p>Scope: biallelic SNV record-ALT, original record FILTER and callable BED rules. GT and FORMAT FT are not newly interpreted. No RTG, VCF normalization or variant calling was run for this export. GATK+FreeBayes is the intersection reference. Fixed R functions, colors, dimensions, jitter seed and height=0 are retained.</p><p>Paired F1 inference is displayed only for complete pairing with at least six independent patients under this project’s display rule. Other scopes do not enable the module. Smart-seq2 paired significance testing is not implemented in its validated source workflow.</p>'
 lineage=out/'provenance/benchmark_lineage.json'
 if lineage.is_file():
  record=json.loads(lineage.read_text())
  methods+='<p>Original benchmark RTG tasks: '+esc(record.get('original_benchmark_rtg_tasks','Unknown'))+'; report generation RTG tasks: 0; interpretation retry RTG tasks: 0.</p>'
 methods+=''.join('<p>'+esc(s)+'</p>' for s in manifest['unavailable'])
 version_file=out/'provenance/source_versions.json';versions=json.loads(version_file.read_text()) if version_file.exists() else {}
 version_rows=[{'Software':k,'Recorded benchmark version':str(versions[k]).splitlines()[0]} for k in ['scmut-bench-agent','python','rtg','bcftools'] if versions.get(k)]
 for path in sorted(out.glob('**/provenance/R_session.txt')):
  line=path.read_text(errors='replace').splitlines()
  if line:version_rows.append({'Software':'R plotting session','Recorded benchmark version':line[0]});break
 body+=fold('Methods and reproducibility',methods+tbl(version_rows)+'<p>Report format: UI Round 003. Source hashes, full paths and execution records accompany the analysis package.</p>')+'</section>'
 css='''body{font:15px/1.65 system-ui,sans-serif;color:#173c47;background:#f5f9fa;margin:0}header{display:flex;align-items:center;gap:16px;background:#073f49;color:white;padding:28px 4vw}.brand-logo{width:44px;height:44px}h1{margin:2px 0;font-size:28px}.brand{font-weight:650}section,nav{margin:20px 4vw;padding:24px;background:white;border:1px solid #dce7ea;border-radius:12px}nav{display:flex;gap:18px;flex-wrap:wrap;padding:14px 24px}a{color:#087b89}h2,h3,h4,h5{color:#105364}h3{font-size:23px;margin-top:32px}h4{font-size:19px}h5{font-size:17px}.cards,.downloads{display:flex;gap:14px;flex-wrap:wrap}.cards div,.downloads a{padding:14px 24px;background:#eaf5f5;border-radius:9px}.cards strong{display:block;font-size:28px}.cards span,.notice{font-size:13px}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:9px;border-bottom:1px solid #e0e8eb;text-align:left}th{background:#eff7f8}.table-wrap{overflow:auto}details{margin:12px 0;padding:12px;border:1px solid #dce7ea;border-radius:7px}summary{cursor:pointer;color:#087582}figure{display:inline-block;vertical-align:top;margin:8px 8px 8px 0;max-width:100%}figure img{width:580px;max-width:100%;height:auto}.interpretation{border-left:3px solid #60aaa5;padding:0 18px;margin:20px 0;max-width:1100px}.interpretation p{margin:12px 0}.notice{color:#61747b}@media(max-width:700px){section,nav{margin:12px;padding:14px}header{padding:20px}h1{font-size:24px}}'''
 text='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>scMut Benchmark Results</title>'+favicon()+'<style>'+css+'</style></head><body>'+body+'</body></html>'
 tmp=out/'report.html.tmp';tmp.write_text(text);tmp.replace(out/'report.html')

def rerender(out):
 from .scoped_tools import UnifiedTools
 out=Path(out);u=UnifiedTools(out,out.parent/('view_'+out.name));d=json.loads((out/'benchmark/results.json').read_text());m=json.loads((out/'scope_manifest.json').read_text());strata=[]
 for ct in (sorted(m['scope']['cell_types']) if u.kind=='celltype' else ['Smart-seq2' if u.kind=='smartseq' else 'Pool']):
  root=out/'cell_types'/ct if u.kind=='celltype' else out
  if u.kind=='smartseq':t={'counts':d['patient_counts'],'checks':[],'summaries':d['summaries'],'means':d['concordance_summary'],'sensitivity':d['reference_sensitivity']}
  else:t={'counts':read(root/'tables/variant_counts.tsv'),'checks':read(root/'tables/input_checks.tsv'),'summaries':u.backend.summaries([r for r in d['per_sample'] if (r.get('cell_type') or 'Pool')==ct]),'means':read(root/'tables/jaccard_mean.tsv'),'sensitivity':[r for r in d['reference_sensitivity'] if (r.get('cell_type') or 'Pool')==ct]}
  strata.append((ct,root,t))
 render(out,u,d,m,strata)

def archives(out):
 """Keep the existing table/figure grouping, then make the complete package portable."""
 import zipfile
 from .saved_report import archives as existing_archives
 out=Path(out);existing_archives(out);tmp=out/'complete_results.zip.tmp'
 with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
  for p in out.rglob('*'):
   if p.is_file() and p.name!='complete_results.zip' and not p.name.endswith('.tmp'):
    if p==out/'report.html':
     # An extracted package cannot contain itself. Its HTML keeps all other downloads.
     text=p.read_text().replace('<a download href="complete_results.zip">Complete analysis package</a>','<span>Complete analysis package: this extracted directory contains the package contents.</span>')
     z.writestr('report.html',text)
    else:z.write(p,p.relative_to(out))
 tmp.replace(out/'complete_results.zip')
