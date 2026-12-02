"""Config-driven Smart-seq2 wrapper; isolated cell BEDs, unchanged RTG engine."""
import copy,hashlib,json,shutil,subprocess,sys
from concurrent.futures import ThreadPoolExecutor,ProcessPoolExecutor,as_completed
import multiprocessing
from pathlib import Path
from .inputs import InputError,dump,sha
from .engine import Engine,software_versions
from .presentation import write_tsv
from .smartseq_inputs import load
from .smartseq_stats import describe


def inspect_engine(pair):
    """Independent read-only cell inspection; Engine state is returned, not shared."""
    c,e=pair;e.inspect();return c,e

def run_pipeline(path,spec=None):
    path=Path(path).resolve();spec,cfg,cells,missing=load(path)
    resolve=lambda p:(path.parent/p).resolve()
    out=resolve(spec['output'])
    if out.exists():raise InputError('Output exists; choose a new directory: '+str(out))
    rscript=shutil.which(spec.get('rscript','Rscript'))
    required=['bcftools']+(['rtg'] if cfg['backend']=='rtg' else [])
    if not rscript or any(not shutil.which(p) for p in required):raise InputError('Rscript/bcftools/RTG dependency missing')
    subprocess.run([rscript,'--vanilla','-e','for(p in c("ggplot2","dplyr","tidyr","pheatmap","scales")) if(!requireNamespace(p,quietly=TRUE)) stop(paste("Missing R package",p))'],check=True,timeout=60)
    out.mkdir(parents=True);(out/'benchmark').mkdir();(out/'tables').mkdir();(out/'provenance').mkdir()
    dump(out/'pipeline_config.json',spec);dump(out/'benchmark/config.json',cfg)
    policy=spec['smartseq'];versions=software_versions(cfg)
    dump(out/'benchmark/plan.json',{'config':cfg,'smartseq':policy,'versions':versions,'actions':['inspect all cell bindings','evaluate fixed SNV record-ALT per cell','patient-first summaries','fixed Smart R plots','report']})
    engines=[];binding=[]
    for c in cells:
        sub=copy.deepcopy(cfg)
        sub['calls']=[r for r in sub['calls'] if r['unit']==c['cell'] and Path(r['vcf']).is_file()]
        sub['truths']=[{**r,'bed':c['bed']} for r in sub['truths'] if r['sample']==c['sample']]
        for row in sub['calls']:
            for truth in sub['truths']:
                binding.append({'patient':c['sample'],'cell':c['cell'],'wes_id':c['wes_id'],'caller':row['caller'],'vcf':row['vcf'],'vcf_sample':row.get('vcf_sample'),'reference_id':truth['reference_id'],'truth_vcf':truth['vcf'],'truth_sample':truth.get('vcf_sample'),'bed':c['bed']})
        if not sub['calls']:continue
        dest=out/'cells'/c['cell'];dest.mkdir(parents=True)
        dump(dest/'config.json',sub);e=Engine(sub,dest);engines.append((c,e))
    if not engines:raise InputError('No available cell/caller inputs; evaluation cannot proceed')
    write_tsv(out/'tables/input_pairing.tsv',binding);write_tsv(out/'tables/missing_inputs.tsv',missing)
    print(f'Inspecting {len(cells)} cells / {len({c["sample"] for c in cells})} patients before any evaluation',flush=True)
    with ProcessPoolExecutor(max_workers=policy['workers'],mp_context=multiprocessing.get_context('spawn')) as executor:
        engines=list(executor.map(inspect_engine,engines))
    findings=[{**f,'cell':c['cell'],'sample':c['sample']} for c,e in engines for f in e.findings]
    dump(out/'benchmark/findings.json',findings)
    if any(r['severity']=='error' for r in findings):raise InputError('Input inspection blocked evaluation; see benchmark/findings.json')
    # Legacy generic-Engine warnings remain in leaf logs; wrapper supplies validated per-cell binding and hierarchy.
    results={};commands=[];completed=0
    def evaluate(pair):
        c,e=pair;e.evaluate();return c,e
    with ThreadPoolExecutor(max_workers=policy['workers']) as executor:
        pending=[executor.submit(evaluate,p) for p in engines]
        for future in as_completed(pending):
            c,e=future.result();results[c['cell']]=(c,e);completed+=1
            print(f'Evaluated cells {completed}/{len(engines)}: {c["sample"]}/{c["cell"]}',flush=True)
    raw=[];concordance=[];counts=[]
    for cell in sorted(results):
        c,e=results[cell];commands.extend(e.commands)
        for r in e.results['per_sample']:
            raw.append({**r,'cell':cell,'wes_id':c['wes_id'],'bed':c['bed']})
        concordance.extend([{**r,'cell':cell} for r in e.results['concordance']])
        first={}
        for r in e.results['per_sample']:first.setdefault(r['caller'],r)
        for caller,r in first.items():
            counts.append({'sample':c['sample'],'cell':cell,'caller':caller,'n':r['eligible_calls']})
            concordance.append({'sample':c['sample'],'unit':cell,'cell':cell,'platform':'Smart-seq2','level':'cell','caller_a':caller,'caller_b':caller,'jaccard':1.0 if r['eligible_calls'] else None,'intersection':r['eligible_calls'],'union':r['eligible_calls']})
    summary=describe(raw,concordance,counts,policy)
    data={'per_sample':raw,'concordance':concordance,'counts':counts,**summary,'policy':policy,'selected_cells':cells,'missing_inputs':missing}
    dump(out/'benchmark/results.json',data);dump(out/'benchmark/backend_commands.json',commands)
    for name,key in [('performance','per_sample'),('cell_performance','per_cell'),('patient_performance','per_patient'),('summaries','summaries'),('cell_jaccard','concordance'),('patient_jaccard','patient_concordance'),('jaccard_mean','concordance_summary'),('cell_counts','counts'),('patient_counts','patient_counts'),('count_summary','count_summary'),('paired_cells','paired_cells'),('reference_sensitivity','reference_sensitivity')]:
        write_tsv(out/'tables'/(name+'.tsv'),data[key])
    plot(out,rscript,spec.get('reference_labels',{}))
    from .smartseq_report import render
    dump(out/'pipeline_outcome.json',{'status':'complete','model_used':False,'patients':len({c['sample'] for c in cells}),'selected_cells':len(cells),'evaluated_cells':len(results),'reference_evaluations':len(raw),'rtg_tasks':sum('vcfeval' in c for c in commands),'input_config_sha256':sha(path),'versions':versions})
    render(out)
    print('Complete: '+str(out/'report.html'),flush=True)


def plot(out,rscript,labels):
    code=Path(__file__).parent/'plotting'
    (out/'figures').mkdir(exist_ok=True)
    from .presentation import DEFAULT_REFERENCE_LABELS
    resolved={**DEFAULT_REFERENCE_LABELS,**labels}
    data=json.loads((out/'benchmark/results.json').read_text())
    refs={r['reference_id'] for r in data['per_sample']}
    order=[r for r in ['WES_hap_PASS3','WES_GATK_FreeBayes_shared'] if r in refs]+sorted(refs-{'WES_hap_PASS3','WES_GATK_FreeBayes_shared'})
    write_tsv(out/'tables/plot_reference_labels.tsv',[{'reference_id':r,'label':resolved.get(r,r)} for r in order])
    dump(out/'provenance/reference_labels.json',resolved)
    first=None
    for attempt in (1,2):
        with (out/'provenance'/f'R_run_{attempt}.log').open('w') as log:
            subprocess.run([rscript,'--vanilla',str(code/'smartseq_driver.R'),str(code/'fixed_plots.R'),str(out)],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=300)
        hashes={str(p.relative_to(out)):sha(p) for p in list((out/'figures').glob('*.png'))+list((out/'tables').glob('*jitter.tsv'))}
        if first is not None and hashes!=first:raise InputError('Smart-seq2 plot repeatability check failed')
        first=hashes
    for name in ['smartseq_driver.R','smartseq_plots.R','fixed_plots.R']:
        shutil.copy2(code/name,out/'provenance'/name)
    (out/'provenance/plot_module_version.txt').write_text('Smart-seq2 plotting adapter 1.0.0\nSource: scmut_code/09-fig7.Rmd and user-supplied patient-level recall/count/Jaccard code. Fixed seeds, height=0.\nOld fixed_plots.R unchanged.\nTwo consecutive PNG/jitter hashes match.\n')
