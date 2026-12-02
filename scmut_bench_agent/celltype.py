"""10x cell-type orchestration; unchanged evaluator and report per stratum."""
import copy
import html
import json
import re
import shutil
import zipfile
from pathlib import Path
from .inputs import InputError, dump
from .presentation import table, write_tsv


def validate(cfg):
    calls = cfg['calls']
    if any(r['platform'] != '10x' or r['level'] != 'celltype' for r in calls):
        raise InputError('Cell-type workflow requires explicit 10x/celltype metadata')
    for r in calls:
        ct = r.get('cell_type', '')
        if not ct or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_ +.-]*', ct):
            raise InputError('Each celltype call needs an explicit safe cell_type label')
        if r.get('unit') != ct:
            raise InputError('Celltype unit must equal its explicit cell_type; sample stays the patient ID')
    refs = {r['reference_id'] for r in cfg['truths']}
    samples = {r['sample'] for r in calls}
    for s in samples:
        truth = [r for r in cfg['truths'] if r['sample'] == s]
        if cfg['truths'] and {r['reference_id'] for r in truth} != refs:
            raise InputError('Missing patient-matched reference set for '+s)
        for r in [r for r in calls if r['sample'] == s] + truth:
            if not (r.get('bed') or cfg.get('bed')):
                raise InputError('Explicit callable BED required for '+s)
        beds = {r.get('bed') or cfg.get('bed') for r in [r for r in calls if r['sample'] == s] + truth}
        if len(beds) != 1:
            raise InputError('Conflicting patient/cell-type BED assignments for '+s)
        if any(r.get('cell_type') for r in truth):
            raise InputError('Use patient-level truth rows once per sample/reference, without cell_type')
    if cfg['truths'] and (not cfg.get('fasta') or not cfg.get('sdf')) and cfg['backend']=='rtg':
        raise InputError('Cell-type RTG evaluation requires configured FASTA and SDF')


def run(cfg, out, rscript, labels):
    from .engine import Engine
    from .report import render
    validate(cfg)
    types = sorted({r['cell_type'] for r in cfg['calls']})
    engines = []
    pairing = []
    for ct in types:
        sub = copy.deepcopy(cfg)
        sub['calls'] = [r for r in sub['calls'] if r['cell_type'] == ct]
        samples = {r['sample'] for r in sub['calls']}
        sub['truths'] = [r for r in sub['truths'] if r['sample'] in samples]
        dest = out/'cell_types'/ct
        backend = dest/'benchmark'
        backend.mkdir(parents=True)
        dump(backend/'config.json', sub)
        parent_plan=json.loads((out/'benchmark/plan.json').read_text())
        dump(backend/'plan.json',{**parent_plan,'config':sub,'cell_type':ct})
        engine = Engine(sub, backend)
        print('Input inspection: '+ct, flush=True)
        engine.inspect()
        engines.append((ct, dest, engine))
        for c in sub['calls']:
            truths = [t for t in sub['truths'] if t['sample']==c['sample']]
            for t in truths or [None]:
                pairing.append({'sample':c['sample'],'cell_type':ct,'unit':c['unit'],'caller':c['caller'],'vcf':c['vcf'],'vcf_sample':c.get('vcf_sample',''),'reference_id':t['reference_id'] if t else '', 'truth_vcf':t['vcf'] if t else '', 'truth_sample':t.get('vcf_sample','') if t else '', 'bed':c.get('bed') or cfg.get('bed')})
    root = out/'benchmark'
    root.mkdir(exist_ok=True)
    dump(root/'config.json',cfg)
    findings = [{**f,'cell_type':ct} for ct,_,e in engines for f in e.findings]
    dump(root/'findings.json',findings)
    (out/'tables').mkdir(exist_ok=True)
    write_tsv(out/'tables/input_pairing.tsv',pairing)
    if any(f['severity']=='error' for f in findings):
        raise InputError('Cell-type input inspection failed before any evaluation; see benchmark/findings.json')
    combined = {k:[] for k in engines[0][2].results}
    commands = []
    for ct,dest,e in engines:
        print('Benchmark: '+ct,flush=True)
        e.evaluate()
        if cfg['truths']:e.diagnose(['reference_rankings'])
        # Annotation only; no metric, caller population or matching changes.
        for rows in e.results.values():
            for r in rows:r['cell_type']=ct
        e.save_results()
        print('Fixed R plots and report: '+ct,flush=True)
        render(dest/'benchmark',dest,rscript,labels,cell_type=ct)
        for k,rows in e.results.items():combined[k].extend(rows)
        commands.extend(e.commands)
    dump(root/'results.json',combined)
    dump(root/'backend_commands.json',commands)
    for key,filename in [('per_sample','performance'),('summaries','summaries'),('concordance','jaccard_by_sample'),('reference_sensitivity','reference_sensitivity')]:
        write_tsv(out/'tables'/(filename+'.tsv'),combined[key])
    # Combined rows retain cell_type. There is deliberately no all-cell-type mean/rank.
    render_combined(out)
    return len(commands)


def render_combined(out):
    """Unified presentation for a newly evaluated run; no new calculation."""
    from .celltype_report import render
    return render(out, out, inplace=True)
