"""Evidence catalog and strictly validated, template-rendered model selections.

The model chooses fact IDs; numerical strings and scientific statements are
rendered exclusively by code. There is deliberately no free-form HTML/prose.
"""
import csv,hashlib,html,json,math,uuid
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
from .presentation import write_tsv

SECTIONS=('overview','variant_counts','concordance','performance','reference_sensitivity','limitations')

def build(backend,kind):
    query=backend.call('query_results',{});concordance=backend.call('query_concordance',{});comparison=backend.call('compare_results',{'dimension':'references'})
    facts=[]
    def add(section,text,values,evidence):
        f={'id':'F'+str(len(facts)+1),'section':section,'text':text,'values':values,'evidence_ids':evidence,'scope':json.loads(json.dumps(backend.scope))}
        facts.append(f)
    rows=backend.selected();patients=len({r['sample'] for r in rows});units=len({(r['sample'],r['unit']) for r in rows})
    add('overview',f'The selected results include {patients} patients and {units} '+('cells' if kind=='smartseq' else 'evaluation units')+'.',{'patients':patients,'units':units},[query['evidence_id']])
    summaries=query.get('summaries',query.get('summary',[]));ranking={(x.get('cell_type'),x.get('reference',backend.labels.get(x.get('reference_id'),x.get('reference_id')))):x['ranking_applicable'] for x in query['ranking_checks']}
    groups=defaultdict(list)
    for row in summaries:
        ref=row.get('reference',backend.labels.get(row.get('reference_id'),row.get('reference_id')));groups[row.get('cell_type'),ref].append(row)
    for (ct,ref),rr in groups.items():
        label=(ct+' / ' if ct else '')+ref
        finite=lambda m:[r for r in rr if r.get(m) is not None and math.isfinite(r[m])]
        if ranking.get((ct,ref),False) and finite('f1'):
            ordered=sorted(finite('f1'),key=lambda x:(-x['f1'],x['caller']));best=ordered[0]
            text=f"{label}: {best['caller']} has the highest numerical mean F1 ({best['f1']:.3f}) within this selected population."
            if len(ordered)>1:text+=f" {ordered[1]['caller']} has F1 {ordered[1]['f1']:.3f}."
            add('performance',text,{'stratum':ct,'reference':ref,'rows':ordered[:2]},[query['evidence_id']])
            top=sorted(finite('recall'),key=lambda x:(-x['recall'],x['caller']))[0]
            if top.get('precision') is not None:
                add('performance',f"{label}: {top['caller']} has the highest numerical mean Recall ({top['recall']:.3f}), with Precision {top['precision']:.3f} and F1 {top['f1']:.3f}.",{'stratum':ct,'reference':ref,'row':top},[query['evidence_id']])
        else:add('performance',f'{label}: caller ranking is unavailable because fewer than two callers have the same defined evaluation population.',{'stratum':ct,'reference':ref,'ranking_applicable':False},[query['evidence_id']])
    conc=concordance.get('concordance_summary',concordance.get('summary',[]));gg=defaultdict(list)
    for r in conc:
        value=r.get('jaccard',r.get('mean_jaccard'))
        if r['caller_a']!=r['caller_b'] and value is not None:gg[r.get('cell_type')].append((value,r))
    for ct,rr in gg.items():
        v,r=sorted(rr,key=lambda x:(-x[0],x[1]['caller_a'],x[1]['caller_b']))[0];label=(ct+': ' if ct else '')
        add('concordance',f"{label}{r['caller_a']} and {r['caller_b']} have the highest observed off-diagonal mean Jaccard ({v:.3f}) in this scope.",r,[concordance['evidence_id']])
    paired=comparison.get('patient_changes',comparison.get('paired_rows',[]));gg=defaultdict(list)
    for r in paired:gg[r.get('cell_type'),r['caller']].append(r)
    for (ct,caller),rr in gg.items():
        vals={m:[r['delta_'+m+'_pp'] for r in rr if r.get('delta_'+m+'_pp') is not None] for m in ('precision','recall','f1')}
        means={m:sum(v)/len(v) if v else None for m,v in vals.items()};n=len({r['sample'] for r in rr});label=(ct+' / ' if ct else '')+caller
        if all(v is not None for v in means.values()):
            add('reference_sensitivity',f"{label}: {backend.labels['WES_GATK_FreeBayes_shared']} − {backend.labels['WES_hap_PASS3']} changes mean Precision by {means['precision']:+.1f}, Recall by {means['recall']:+.1f} and F1 by {means['f1']:+.1f} percentage points across {n} paired patients.",{'stratum':ct,'caller':caller,'paired_patients':n,'metric_defined_patients':{k:len(v) for k,v in vals.items()},'delta_pp':means},[comparison['evidence_id']])
    # Reference-ranking stability on complete common, finite-F1 paired patients.
    strata=defaultdict(list)
    for r in paired:strata[r.get('cell_type')].append(r)
    for ct,rr in strata.items():
        bypatient=defaultdict(dict)
        for r in rr:
            base=r.get('f1_base');inter=r.get('f1_intersection')
            if kind!='smartseq':
                hit=[x for x in rows if x['sample']==r['sample'] and x['caller']==r['caller'] and backend.cell_type(x)==ct]
                base=next((x['f1'] for x in hit if x['reference_id']=='WES_hap_PASS3'),None);inter=next((x['f1'] for x in hit if x['reference_id']=='WES_GATK_FreeBayes_shared'),None)
            if base is not None and inter is not None:bypatient[r['sample']][r['caller']]=(base,inter)
        callers=set(backend.scope['callers']);complete=[x for x in bypatient.values() if set(x)==callers]
        if len(callers)>=2 and complete:
            means={c:(sum(x[c][0] for x in complete)/len(complete),sum(x[c][1] for x in complete)/len(complete)) for c in sorted(callers)}
            ranks=lambda i:{c:1+sum(means[o][i]>means[c][i] for o in means) for c in means}
            a,b=ranks(0),ranks(1);changed=sum(a[c]!=b[c] for c in means)
            add('reference_sensitivity',f"{ct+': ' if ct else ''}{changed} of {len(callers)} callers change mean-F1 rank between the two references on {len(complete)} complete paired patients.",{'stratum':ct,'paired_patients':len(complete),'rank_base':a,'rank_intersection':b,'changed':changed},[comparison['evidence_id']])
    # Counts from saved computed tables; never inspect VCF or infer from images.
    if kind=='smartseq':
        data=backend.calculations();cc=data['count_summary'];sources=[str(backend.source)]
    else:
        cc=[];sources=[];types=backend.scope['cell_types'] or [None]
        for ct in types:
            p=backend.run/('cell_types/'+ct if ct else '')/'tables/variant_counts.tsv'
            if not p.is_file():continue
            sources.append(str(p));g=defaultdict(list)
            for r in csv.DictReader(p.open(),delimiter='\t'):
                if r['Sample'] in backend.scope['samples'] and r['tool'] in backend.scope['callers']:g[r['tool']].append(int(r['n']))
            cc.extend({'caller':c,'cell_type':ct,'mean_variant':sum(v)/len(v),'patients':len(v)} for c,v in g.items())
    g=defaultdict(list)
    for r in cc:g[r.get('cell_type')].append(r)
    for ct,rr in g.items():
        r=sorted(rr,key=lambda r:(-r['mean_variant'],r['caller']))[0]
        add('variant_counts',f"{ct+': ' if ct else ''}{r['caller']} has the highest mean eligible SNV record count ({r['mean_variant']:,.0f}) in this scope.",{'stratum':ct,'row':r,'saved_tables':sources},[query['evidence_id']])
    add('limitations','These results support comparisons within the supplied reference sets and selected evaluation population; biological or technical causes require additional evidence.',{'unsupported':['causal mechanisms','depth','VAF','annotation']},[query['evidence_id']])
    add('limitations','The evaluated scope is biallelic SNV record-ALT; raw GT matching, indels and structural variants are outside this result set.',{'variant_scope':'biallelic SNV record-ALT'},[query['evidence_id']])
    if kind=='smartseq':
        raw=backend.calculations()['per_cell'];n=len({r['unit'] for r in raw});after=len({r['unit'] for r in raw if r['included']})
        add('overview',f"Performance summaries retain {after} of {n} evaluated cells under TP_truth + FN ≥ {backend.policy['minimum_truth']}; patient means receive equal weight.",{'cells_before':n,'cells_after':after,'policy':backend.policy,'metric_specific_counts':summaries},[query['evidence_id']])
    source_files={'benchmark/results.json':backend.source_hash}
    for name in ['benchmark/config.json','pipeline_config.json']:
        path=backend.run/name
        if path.is_file():source_files[name]=hashlib.sha256(path.read_bytes()).hexdigest()
    for path in backend.run.glob('**/tables/variant_counts.tsv'):
        if 'analyses' not in path.relative_to(backend.run).parts:source_files[str(path.relative_to(backend.run))]=hashlib.sha256(path.read_bytes()).hexdigest()
    return {'source_files':source_files,'facts':facts,'inputs':[{'tool':'query_results','arguments':{},'result':query},{'tool':'query_concordance','arguments':{},'result':concordance},{'tool':'compare_results','arguments':{'dimension':'references'},'result':comparison}],'run_id':backend.run.name,'level':kind,'source':str(backend.source),'source_sha256':backend.source_hash,'scope':json.loads(json.dumps(backend.scope))}


def validate(selection,catalog):
    if not isinstance(selection,dict) or set(selection)!=set(SECTIONS):raise ValueError('Summary must contain exactly the registered sections')
    index={f['id']:f for f in catalog['facts']};used=[]
    for section,ids in selection.items():
        if not isinstance(ids,list) or len(ids)>2 or any(not isinstance(x,str) for x in ids):raise ValueError('Choose zero to two fact IDs per module')
        if len(ids)!=len(set(ids)):raise ValueError('Duplicate summary fact')
        for fid in ids:
            if fid not in index or index[fid]['section']!=section:raise ValueError('Unknown fact or wrong module')
            used.append(fid)
    if not selection['overview'] or not selection['limitations']:raise ValueError('Scope and limitations are required')
    for section in ('variant_counts','concordance','performance','reference_sensitivity'):
        if any(f['section']==section for f in catalog['facts']) and not selection[section]:raise ValueError('Available result module omitted: '+section)
    return selection


def generate(run,session):
    from .unified_agent import UnifiedClient
    c=UnifiedClient(run,session)
    try:
        c.ask('Generate a concise English structured report summary for the entire current run. Call summary_facts, then submit_summary selecting the most useful fact IDs for every available module. Prefer reference-change and ranking-stability facts in sensitivity. Do not create outputs or propose a plan. Finish briefly with evidence.')
        if c.analysis.summary_selection is None:raise ValueError('No validated structured summary returned')
        return c.analysis.summary_selection
    finally:c.close()


def render_selection(bundle,out):
    catalog=bundle['catalog'];chosen=validate(bundle['selection'],catalog);out=Path(out)
    p=Path(catalog['source'])
    # Source may be unavailable in a portable export; always compare with copied result.
    actual=out/'benchmark/results.json'
    if hashlib.sha256(actual.read_bytes()).hexdigest()!=catalog['source_sha256']:raise ValueError('Summary source does not match report run')
    for name,digest in catalog.get('source_files',{}).items():
        path=(out/name).resolve()
        if out.resolve() not in path.parents or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:raise ValueError('Summary input table/config changed: '+name)
    write_tsv(out/'tables/summary_evidence.tsv',[{**f,'values':json.dumps(f['values'],ensure_ascii=False),'scope':json.dumps(f['scope']),'evidence_ids':','.join(f['evidence_ids'])} for f in catalog['facts']])
    (out/'provenance/validated_summary.json').write_text(json.dumps(bundle,ensure_ascii=False,indent=2))
    selected=[fid for ids in chosen.values() for fid in ids]
    # The visible narrative is placed by summary_layout next to each existing PNG.
    # Keep original model choices and all facts in the downloadable provenance.
    text='<details id="summary-provenance"><summary>Summary evidence and provenance</summary><p>Model: '+html.escape(str(bundle.get('model','unavailable')))+'; generated '+html.escape(bundle['generated_at'])+'.</p><p><a href="tables/summary_evidence.tsv">Download summary evidence</a> · <a href="provenance/summary_layout.json">Panel evidence and scope</a></p>'
    text+='<p>Scope: '+html.escape(json.dumps(catalog['scope']))+'.</p>'
    text+='<!-- PANEL_EVIDENCE -->'
    index={f['id']:f for f in catalog['facts']}
    for fid in selected:
        fact=index[fid];text+='<p id="evidence-'+fid+'">'+fid+': '+html.escape(', '.join(fact['evidence_ids']))+'; source SHA256 '+catalog['source_sha256']+'.</p>'
    for fid in chosen['limitations']:text+='<p>'+html.escape(index[fid]['text'])+'</p>'
    return text+'</details>'
