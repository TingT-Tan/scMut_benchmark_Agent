"""Rebuild a selected report exclusively from saved evaluation records.
No evaluator, VCF scanner or original HTML/PNG copy. Fixed R drivers only.
"""
import csv,json,copy,hashlib,subprocess,base64,html,zipfile
from pathlib import Path
from collections import defaultdict
from .scoped_tools import UnifiedTools
from .smartseq_stats import describe
from .presentation import table,DEFAULT_REFERENCE_LABELS

def dump(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2))
def read(p):
    if not p.is_file():return []
    with p.open() as f:return list(csv.DictReader(f,delimiter='\t'))
def write(p,rows,columns=()):
    p.parent.mkdir(parents=True,exist_ok=True);keys=list(dict.fromkeys(k for r in rows for k in r)) or list(columns)
    with p.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys,delimiter='\t');w.writeheader()
        for row in rows:w.writerow({k:('NA' if v is None else v) for k,v in row.items()})
def source_hashes(run):
    paths=[run/'benchmark/results.json',run/'benchmark/config.json',run/'pipeline_config.json']
    paths+=list((run/'tables').glob('*.tsv'))+list((run/'cell_types').glob('*/tables/*.tsv'))
    return {str(p.relative_to(run)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file() and not p.is_symlink()}
def prepare(run,scope,out):
    run,out=Path(run).resolve(),Path(out).resolve()
    if out.exists():raise ValueError('New independent output directory required')
    if run==out or run in out.parents:raise ValueError('Selected report must not be inside its source run')
    # Callers provide a sibling job output; never alter source contents.
    u=UnifiedTools(run,out.parent/('query_'+out.name),'Rscript');u.backend.call('select_scope',{k:v for k,v in scope.items() if not (u.kind=='pool' and k=='cell_types' and v==[])});scope=copy.deepcopy(u.scope);rows=copy.deepcopy(u.backend.selected())
    if not rows:raise ValueError('Selected scope has no saved evaluations')
    out.mkdir(parents=True);(out/'benchmark').mkdir();(out/'tables').mkdir();(out/'figures/per_sample').mkdir(parents=True);(out/'provenance').mkdir()
    source=json.loads((run/'benchmark/results.json').read_text());cfg=json.loads((run/'benchmark/config.json').read_text());spec=json.loads((run/'pipeline_config.json').read_text())
    samples={r['sample'] for r in rows};units={(r['sample'],r['unit']) for r in rows};refs={r['reference_id'] for r in rows};callers=set(scope['callers']);cts=set(scope.get('cell_types',[]))
    cfg['calls']=[c for c in cfg['calls'] if c['sample'] in samples and c['caller'] in callers and (c['sample'],c['unit']) in units]
    cfg['truths']=[c for c in cfg['truths'] if c['sample'] in samples and c['reference_id'] in refs]
    spec['output']=str(out)
    if 'sample_beds' in spec:spec['sample_beds']={s:p for s,p in spec['sample_beds'].items() if s in samples}
    pairs=[r for r in source['concordance'] if (r['sample'],r['unit']) in units and r['caller_a'] in callers and r['caller_b'] in callers]
    data={'per_sample':rows,'concordance':pairs}
    if u.kind=='smartseq':
        policy={**source['policy'],'callers':scope['callers'],'reference_order':[ref for label in scope['references'] for ref in u.labels if u.labels[ref]==label]}
        counts=[r for r in source['counts'] if (r['sample'],r['cell']) in units and r['caller'] in callers]
        data.update(describe(rows,pairs,counts,policy));data.update(policy=policy,counts=counts,selected_cells=[r for r in source['selected_cells'] if (r['sample'],r['cell']) in units],missing_inputs=[r for r in source['missing_inputs'] if r.get('sample') in samples and r.get('caller') in callers])
        spec['smartseq']={**spec['smartseq'],'callers':scope['callers']}
    else:
        data.update(summaries=u.backend.summaries(rows),reference_sensitivity=u.backend.call('compare_results',{'dimension':'references'})['paired_rows'],ranking_checks=u.backend.call('query_results',{})['ranking_checks'])
    if u.kind!='smartseq':
        for summary in data['summaries']:
            peers=[s for s in data['summaries'] if s['reference']==summary['reference'] and s.get('cell_type')==summary.get('cell_type')]
            applicable=next((c['ranking_applicable'] for c in data['ranking_checks'] if c['reference']==summary['reference'] and c.get('cell_type')==summary.get('cell_type')),False)
            summary['rank_f1']=1+sum(s['f1']>summary['f1'] for s in peers if s['f1'] is not None) if applicable and summary['f1'] is not None else None
    if u.kind=='smartseq':
        for summary in data['summaries']:
            applicable=next((c['ranking_applicable'] for c in data['ranking_checks'] if c['reference_id']==summary['reference_id']),False)
            summary['rank_f1']=1+sum(s['f1']>summary['f1'] for s in data['summaries'] if s['reference_id']==summary['reference_id'] and s['f1'] is not None) if applicable and summary['f1'] is not None else None
    expected_samples=set(scope.get('samples',scope.get('patients',[])))
    if expected_samples-samples:raise ValueError('Requested patients have no saved data for this scope: '+', '.join(sorted(expected_samples-samples)))
    internal_refs={k for k,v in u.labels.items() if v in scope['references']}
    if u.kind=='smartseq':expected_units=[(r['sample'],r['cell']) for r in source['selected_cells'] if r['sample'] in expected_samples and (scope['cells'] is None or r['cell'] in scope['cells'])]
    elif u.kind=='celltype':expected_units=[(s,ct) for s in expected_samples for ct in scope['cell_types']]
    else:expected_units=sorted({(r['sample'],r['unit']) for r in source['per_sample'] if r['sample'] in expected_samples})
    actual={(r['sample'],r['unit'],r['caller'],r['reference_id']) for r in rows}
    missing=[{'sample':s,'unit':unit,'caller':c,'reference_id':ref,'status':'No saved evaluation; not zero'} for s,unit in expected_units for c in callers for ref in internal_refs if (s,unit,c,ref) not in actual]
    write(out/'tables/missing_evaluations.tsv',missing,['sample','unit','caller','reference_id','status'])
    original={'patients':len({r['sample'] for r in source['per_sample']}),'callers':len({r['caller'] for r in source['per_sample']}),'references':len({r.get('reference_id') for r in source['per_sample']}),'comparisons':len(source['per_sample'])}
    manifest={'input_sha256':source_hashes(run),'source_run':str(run),'source_sha256':hashlib.sha256((run/'benchmark/results.json').read_bytes()).hexdigest(),'scope':scope,'original_population':original,'report_population':{'patients':len(samples),'callers':len(callers),'references':len(refs),'comparisons':len(rows),'evaluation_units':len(units)},'mode':'saved-result subset; no RTG/variant calling','unavailable':[]}
    if missing:manifest['unavailable'].append(str(len(missing))+' requested evaluation combinations have no saved records. They are listed in tables/missing_evaluations.tsv and are not filled with zero.')
    manifest['missing_evaluations']=len(missing)
    manifest['original_population']['cell_types']=len({r.get('cell_type') for r in source['per_sample'] if r.get('cell_type')})
    manifest['report_population']['cell_types']=len(cts)
    dump(out/'benchmark/config.json',cfg);dump(out/'benchmark/results.json',data);dump(out/'pipeline_config.json',spec);dump(out/'scope_manifest.json',manifest)
    return u,data,manifest

def pooled_tables(run,root,rows,pairs,u,ct=None):
    t=root/'tables';f=root/'figures';t.mkdir(parents=True,exist_ok=True);(f/'per_sample').mkdir(parents=True,exist_ok=True);(root/'provenance').mkdir(exist_ok=True)
    samples={r['sample'] for r in rows};callers={r['caller'] for r in rows};refs={r['reference_id'] for r in rows};labels=u.labels
    source=run/('cell_types/'+ct if ct else '')/'tables'
    checks=[r for r in read(source/'input_checks.tsv') if r['Sample'] in samples and r['Caller or reference'] in callers|{labels.get(x,x) for x in refs}|refs]
    counts=[r for r in read(source/'variant_counts.tsv') if r['Sample'] in samples and r['tool'] in callers]
    unavailable=[]
    keys=[(r['Sample'],r['tool']) for r in counts]
    if len(keys)!=len(set(keys)):raise ValueError('Duplicate saved count records; resolve source data')
    count_index={(r['Sample'],r['tool']):int(r['n']) for r in counts}
    for row in rows:
        if (row['sample'],row['caller']) in count_index and row.get('eligible_calls') is not None and count_index[row['sample'],row['caller']]!=row['eligible_calls']:raise ValueError('Saved count and evaluation scope disagree')
    if len(counts)!=len(samples)*len(callers):unavailable.append('Some saved deduplicated counts are unavailable; no zero filling or full-scope fallback is used.')
    if not checks:unavailable.append('Selected input checks unavailable; no new VCF scan performed.')
    write(t/'input_checks.tsv',checks,['Sample','Caller or reference','Status']);write(t/'variant_counts.tsv',counts,['Sample','tool','n'])
    if ct:write(t/'plot_scope.tsv',[{'cell_type':ct}])
    write(t/'performance.tsv',rows);write(t/'plot_performance.tsv',[{'Sample':r['sample'],'Tool':r['caller'],'Precision':r['precision'],'Sensitivity':r['recall'],'F_measure':r['f1'],'Reference':labels.get(r['reference_id'],r['reference_id'])} for r in rows],['Sample','Tool','Precision','Sensitivity','F_measure','Reference'])
    sums=u.backend.summaries(rows)
    for row in sums:
        peers=[r for r in rows if u.labels.get(r['reference_id'],r['reference_id'])==row['reference']]
        pops=[{r['sample'] for r in peers if r['caller']==c and r.get('f1') is not None} for c in sorted(callers)]
        applicable=len(pops)>=2 and bool(pops[0]) and all(p==pops[0] for p in pops)
        group=[s for s in sums if s['reference']==row['reference'] and s.get('f1') is not None]
        row['rank_f1']=1+sum(s['f1']>row['f1'] for s in group) if applicable and row['f1'] is not None else None
    write(t/'summaries.tsv',sums)
    groups=defaultdict(list)
    for r in pairs:groups[r['caller_a'],r['caller_b']].append(r)
    means=[{'caller_a':a,'caller_b':b,'jaccard':sum(v)/len(v) if v else None,'N':len(v)} for (a,b),rr in groups.items() for v in [[r['jaccard'] for r in rr if r['jaccard'] is not None]]]
    write(t/'jaccard_by_sample.tsv',pairs,['sample','caller_a','caller_b','jaccard']);write(t/'jaccard_mean.tsv',means,['caller_a','caller_b','jaccard','N'])
    # Recompute selected paired changes using the existing backend, never filter a pre-averaged delta.
    allpairs=u.backend.call('compare_results',{'dimension':'references'})['paired_rows'];sens=[r for r in allpairs if r.get('cell_type')==ct]
    write(t/'reference_sensitivity.tsv',sens,['sample','caller','delta_precision_pp','delta_recall_pp','delta_f1_pp'])
    write(t/'plot_sensitivity.tsv',[{'Sample':r['sample'],'Tool':r['caller'],'Metric':m,'Delta':r['delta_'+k+'_pp'],'Direction':r['direction']} for r in sens for k,m in [('precision','Precision'),('recall','Recall'),('f1','F1')]],['Sample','Tool','Metric','Delta','Direction'])
    ranks=[]
    for r in rows:
        rr=[x for x in rows if x['sample']==r['sample'] and x['reference_id']==r['reference_id'] and x['f1'] is not None]
        ranks.append({'Sample':r['sample'],'Tool':r['caller'],'Reference':labels.get(r['reference_id'],r['reference_id']),'Rank':1+sum(x['f1']>r['f1'] for x in rr) if r['f1'] is not None and len(callers)>1 and len({x['caller'] for x in rr})==len(callers) else None})
    write(t/'per_sample_ranks.tsv',ranks,['Sample','Tool','Reference','Rank'])
    if len(refs)>=2 and len(callers)>=2:write(t/'plot_ranks.tsv',ranks,['Sample','Tool','Reference','Rank'])
    else:write(t/'plot_ranks.tsv',[{'Status':'Not applicable: requires two references and two callers'}])
    for ref in refs:write(t/('performance_'+ref+'.tsv'),[r for r in rows if r['reference_id']==ref])
    return {'unavailable':unavailable,'checks':checks,'counts':counts,'summaries':sums,'means':means,'pairs':pairs,'sensitivity':sens,'ranks':ranks}

def build(run,scope,out,rscript='Rscript'):
    run=Path(run).resolve();out=Path(out).resolve();u,data,manifest=prepare(run,scope,out);code=Path(__file__).parent/'plotting';strata=[];commands=[]
    if u.kind=='smartseq':
        mapping={'performance':'per_sample','cell_performance':'per_cell','patient_performance':'per_patient','summaries':'summaries','cell_jaccard':'concordance','patient_jaccard':'patient_concordance','jaccard_mean':'concordance_summary','cell_counts':'counts','patient_counts':'patient_counts','count_summary':'count_summary','paired_cells':'paired_cells','reference_sensitivity':'reference_sensitivity'}
        headers={'reference_sensitivity':['sample','caller','delta_f1_pp'],'paired_cells':['sample','caller','f1_base','f1_intersection']}
        for name,key in mapping.items():write(out/'tables'/(name+'.tsv'),data[key],headers.get(name,()))
        eligibility=[]
        for ref in sorted({r['reference_id'] for r in data['per_cell']}):
            raw=[r for r in data['per_cell'] if r['reference_id']==ref];eligible=[r for r in raw if r['included']]
            eligibility.append({'Reference':u.labels.get(ref,ref),'Cells before':len({r['unit'] for r in raw}),'Cells after':len({r['unit'] for r in eligible}),'Evaluations before':len(raw),'Evaluations after':len(eligible)})
        write(out/'tables/eligibility_counts.tsv',eligibility)
        labels=[{'reference_id':ref,'label':u.labels.get(ref,ref)} for ref in [x for label in u.scope['references'] for x in u.labels if u.labels[x]==label]];write(out/'tables/plot_reference_labels.tsv',labels)
        commands.append({'argv':[rscript,'--vanilla',str(code/'smartseq_driver.R'),str(code/'fixed_plots.R'),str(out)],'shell':False})
        with (out/'provenance/R.log').open('w') as log:subprocess.run(commands[-1]['argv'],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=300)
        strata=[('Smart-seq2',out,{'counts':data['patient_counts'],'summaries':data['summaries'],'means':data['concordance_summary'],'sensitivity':data['reference_sensitivity'],'checks':[]})]
        manifest['unavailable'].append('Smart-seq2 paired significance tests are not implemented in the validated source workflow; not run.')
    else:
        types=sorted({r.get('cell_type') for r in data['per_sample']},key=lambda x:x or '')
        for ct in types:
            target=out/'cell_types'/ct if ct else out;rr=[r for r in data['per_sample'] if r.get('cell_type')==ct];pairs=[r for r in data['concordance'] if r.get('cell_type')==ct];tables=pooled_tables(run,target,rr,pairs,u,ct)
            commands.append({'argv':[rscript,'--vanilla',str(code/'selected_report_driver.R'),str(code/'fixed_plots.R'),str(target)],'shell':False})
            with (target/'provenance/R.log').open('w') as log:subprocess.run(commands[-1]['argv'],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=300)
            manifest['unavailable'].extend(tables['unavailable'])
            strata.append((ct or 'Pool',target,tables))
        if u.kind=='celltype':
            for name,key in [('performance','per_sample'),('summaries','summaries'),('reference_sensitivity','reference_sensitivity')]:write(out/'tables'/(name+'.tsv'),data[key])
    dump(out/'provenance/plot_commands.json',commands)
    for p in code.glob('*.R'): (out/'provenance'/p.name).write_bytes(p.read_bytes())
    if source_hashes(run)!=manifest['input_sha256']:raise ValueError('Source files changed during selected-report execution')
    dump(out/'scope_manifest.json',manifest)
    render(out,u,data,manifest,strata)
    dump(out/'pipeline_outcome.json',{'status':'complete','operation':'selected_saved_result_report','rtg_tasks':0,'variant_calling':False,'model_generated_numbers':False,'scope':manifest['scope']})
    versions=json.loads((run/'benchmark/plan.json').read_text()).get('versions',{}) if (run/'benchmark/plan.json').is_file() else {}
    dump(out/'provenance/source_versions.json',versions)
    dump(out/'provenance/fixed_R_hashes.json',{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in code.glob('*.R')})
    with zipfile.ZipFile(out/'complete_results.zip','w',zipfile.ZIP_DEFLATED) as z:
        for p in out.rglob('*'):
            if p.is_file() and p.suffix!='.zip':z.write(p,p.relative_to(out))
    from .report_view import archives
    archives(out)
    return out/'report.html'

def render(out,u,data,manifest,strata):
    from .report_view import render as render_view
    return render_view(out,u,data,manifest,strata)
