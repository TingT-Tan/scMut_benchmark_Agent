"""English Smart-seq2 report using computed patient tables and fixed PNGs."""
import base64,json,zipfile
from pathlib import Path
from .references import direction,pair,reference_ids
from .presentation import table,esc,DEFAULT_REFERENCE_LABELS,write_tsv


def render(out):
    out=Path(out);data=json.loads((out/'benchmark/results.json').read_text());spec=json.loads((out/'pipeline_config.json').read_text())
    labels={r['reference_id']:spec.get('reference_labels',{}).get(r['reference_id'],r['reference_id']) for r in data['per_sample']};policy=data['policy']
    details=lambda title,content:'<details><summary>'+esc(title)+'</summary>'+content+'</details>'
    def img(name):
        p=out/'figures'/(name+'.png')
        return '<img style="width:620px;max-width:100%;height:auto" alt="'+esc(name)+'" src="data:image/png;base64,'+base64.b64encode(p.read_bytes()).decode()+'">' if p.exists() else '<p>No defined patient-level data for this figure.</p>'
    patients=len({c['sample'] for c in data['selected_cells']});cells=len(data['selected_cells']);evaluated=len({r['unit'] for r in data['per_sample']})
    overview={'Patient count':patients,'Selected cells':cells,'Evaluated cells':evaluated,'Caller count':len(policy['callers']),'Reference evaluations':len(data['per_sample']),'Included evaluations':sum(r['included'] for r in data['per_cell'])}
    body='<h1>Smart-seq2 benchmark</h1><h2>Analysis overview</h2>'+table([overview],list(overview))
    body+='<p>Cells are averaged within each patient first; patient means receive equal weight across patients. Cell numbers are not independent patient numbers. Evaluations are cell–caller–reference combinations.</p>'
    body+='<p>Scope: biallelic SNV record-ALT. Each cell uses its explicitly assigned patient/WES reference and callable BED.</p>'
    if spec['evaluation'].endswith('synthetic.json') or all(c['sample'].startswith('Demo') for c in data['selected_cells']):body+='<p>Synthetic validation data.</p>'
    body+='<h2>Input and eligibility checks</h2><p>Performance threshold: '+str(policy['minimum_truth'])+' reference-count units; basis '+esc('TP_truth + FN' if policy['truth_basis']=='reference' else 'TP_call + FN')+'. All raw evaluations are retained; this threshold filters performance summaries only. Paired reference comparisons use the common cells satisfying it at both endpoints.</p>'
    eligibility=[]
    for ref in sorted({r['reference_id'] for r in data['per_cell']}):
        raw=[r for r in data['per_cell'] if r['reference_id']==ref]
        accepted=[r for r in raw if r['included']]
        eligibility.append({'reference_id':ref,'Reference':labels.get(ref,ref),'cells_before':len({r['unit'] for r in raw}),'cells_after':len({r['unit'] for r in accepted}),'evaluations_before':len(raw),'evaluations_after':len(accepted)})
    write_tsv(out/'tables/eligibility_counts.tsv',eligibility)
    body+=table(eligibility,['Reference','cells_before','cells_after','evaluations_before','evaluations_after'],['Reference','Cells before threshold','Cells after threshold','Evaluations before','Evaluations after'])
    body+='<p>Missing input combinations: '+str(len(data['missing_inputs']))+'. Empty existing callsets retain zero calls; undefined metrics stay missing.</p>'
    body+=details('Cell-level evaluation and eligibility',table(data['per_cell'],['sample','cell','caller','reference_id','included','truth_filter_count','tp_call','tp_truth','fp','fn','precision','recall','f1']))
    if data['missing_inputs']:body+=details('Missing inputs',table(data['missing_inputs'],list(data['missing_inputs'][0])))
    body+='<h2>Variant counts</h2>'+img('variant_counts')+'<p>Bars show equal-weight means across patient means; error bars show their sample SD. Counts use all selected evaluated cells, before the performance truth-count threshold.</p>'
    body+=details('Cell and patient counts',table(data['patient_counts'],['sample','caller','n_cells','mean_n','sd_n']))
    body+='<h2>Caller concordance</h2>'+img('jaccard_mean')+'<p>Aggregation: '+esc(policy['jaccard_weighting'])+'. Nonempty self-comparisons equal 1; both-empty comparisons are undefined. Missing callers are not empty sets. Concordance uses all selected evaluated cells.</p>'
    body+=details('Effective patient and cell counts',table(data['concordance_summary'],['caller_a','caller_b','jaccard','defined_patients','defined_cells','weighting']))
    body+='<h2>Caller performance</h2>'
    mapping=[]
    import csv
    with (out/'tables/plot_reference_labels.tsv').open() as f:mapping=list(csv.DictReader(f,delimiter='\t'))
    for i,ref in enumerate(mapping,1):
        rows=[r for r in data['summaries'] if r['reference_id']==ref['reference_id']]
        body+='<h3>'+esc(ref['label'])+'</h3>'+img(f'reference_{i}_PR')+img(f'reference_{i}_F1')+img(f'reference_{i}_Recall')
        body+=table(rows,['caller','patients','evaluated_cells','included_cells','precision','recall','f1'],['Caller','Patients','Evaluated cells','Included cells','Precision','Recall','F1'])
        body+=details('Defined patient counts',table(rows,['caller','precision_defined_patients','recall_defined_patients','f1_defined_patients']))
        body+=details('Patient metrics and defined counts',table([r for r in data['per_patient'] if r['reference_id']==ref['reference_id']],['sample','caller','evaluated_cells','included_cells','precision','precision_defined_cells','recall','recall_defined_cells','f1','f1_defined_cells']))
        clipped=out/'tables'/f'reference_{i}_PR_outside_limits.tsv'
        if clipped.exists():
            with clipped.open() as f:n=sum(1 for _ in csv.DictReader(f,delimiter='\t'))
            if n:body+='<p>'+str(n)+' patient/caller points exceed the fixed PR axis limit of 0.8; their metrics remain in the table.</p>'
    body+='<h2>Reference-set comparison</h2>'
    if data['reference_sensitivity']:
        body+=img('reference_F1_change')+'<p>Direction: '+esc(direction(pair(reference_ids(data['per_sample'])),labels))+'. Patient means use matched cells with defined metrics at both reference endpoints.</p>'
        paired=[]
        for r in data['reference_sensitivity']:
            paired.append({**r,**{k:(f'{v:.1f}' if v is not None else 'NA') for k,v in r.items() if k.startswith('delta_')}})
        body+=details('Patient-level paired changes',table(paired,['sample','caller','paired_cells','f1_defined_cells','delta_precision_pp','delta_recall_pp','delta_f1_pp']))
    else:body+='<p>No eligible paired-reference data are available.</p>'
    body+='<h2>Downloads and methods</h2><p><a href="complete_results.zip">Download complete results</a></p>'
    methods='<p>Per-cell Precision = TP_call/(TP_call+FP), Recall = TP_truth/(TP_truth+FN), F1 is their harmonic mean. Existing zero-denominator rules are retained. Missing values are excluded, never filled with zero; all-undefined means remain missing. Patient F1 averages finite cell F1 values; it is not recomputed from pooled counts.</p>'
    methods+='<p>Summary eligibility uses '+esc('TP_truth + FN' if policy['truth_basis']=='reference' else 'TP_call + FN')+' ≥ '+str(policy['minimum_truth'])+'. The paired reference subset is the intersection of eligible cell/caller records at both endpoints. Counts and concordance remain independent of the reference-specific performance threshold. Jaccard is computed within each cell, averaged over defined cells within each patient, then averaged over defined patient means with equal weight. Cell-level comparisons are retained. Reference names are taken from explicit input metadata.</p>'
    methods+='<p>The primary population remains biallelic SNV record-ALT, record FILTER and 0-based half-open per-cell BED. GT and FORMAT FT are ignored. This restricted mode differs from historical raw-VCF genotype/full-variant evaluation. Source manifest provides patient and WES links; chromosome names do not certify assembly or identity.</p>'
    methods+='<p>Paired significance testing was not run. This run contains '+str(patients)+' patients. The project display requirement is at least six complete independent patients; cell counts cannot substitute for patient counts. Indels, other variant types, causal depth/VAF explanations and other omics are outside this evaluation.</p>'
    methods+='<p>Smart-seq2 fixed plotting adapter 1.0.0 uses the supplied patient-level styles and original reference-change plot. PR limits remain 0–0.8; fixed jitter seed=1 and height=0. Software versions, original rules and parameter records accompany the results.</p>'
    body+=details('Methods and reproducibility',methods)
    (out/'report.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8"><style>body{font:15px/1.5 Arial;max-width:1200px;margin:30px auto;padding:20px}table{border-collapse:collapse;font-size:12px}td,th{border:1px solid #ccd;padding:7px}details{margin:15px 0;padding:10px;border:1px solid #ccd}.table-wrap{overflow:auto}h1,h2,h3{color:#15556c}</style>'+body+'</html>')
    with zipfile.ZipFile(out/'complete_results.zip','w',zipfile.ZIP_DEFLATED) as z:
        for p in out.rglob('*'):
            if p.is_file() and p.suffix!='.zip':z.write(p,p.relative_to(out))
