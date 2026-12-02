"""Explicit cell/patient/WES/BED mapping over the frozen config reader."""
import json,re
from pathlib import Path
from .inputs import load_config,table,resolve,InputError,vcf_samples


def load(path):
    path=Path(path).resolve();spec=json.loads(path.read_text())
    if not isinstance(spec,dict):raise InputError('Pipeline config must be an object')
    allowed={'evaluation','output','reference_labels','rscript','smartseq'}
    if set(spec)-allowed:raise InputError('Unknown Smart-seq2 pipeline fields: '+str(set(spec)-allowed))
    if not {'evaluation','output','smartseq'}<=spec.keys():raise InputError('evaluation, output and smartseq required')
    if not all(isinstance(spec[k],str) and spec[k] for k in ['evaluation','output']):raise InputError('evaluation/output must be nonempty paths')
    policy=spec['smartseq']
    if not isinstance(policy,dict):raise InputError('smartseq must be an explicit policy object')
    required={'cells_manifest','callers','minimum_truth','truth_basis','jaccard_weighting','workers','missing_policy','max_cells'}
    if not required<=set(policy) or set(policy)-required-{'rules'}:raise InputError('Smart-seq2 policy fields must be '+str(sorted(required)))
    fixed_rules={'variant_scope':'biallelic_SNV_record_ALT','performance_aggregation':'cell_mean_then_patient_equal','reference_pairing':'same_cell_caller_both_references_eligible','truth_threshold_scope':'performance_and_paired_reference'}
    if 'rules' in policy and policy['rules']!=fixed_rules:raise InputError('Unsupported change to fixed Smart-seq2 scientific rules')
    if not isinstance(policy['cells_manifest'],str) or not policy['cells_manifest']:raise InputError('cells_manifest path required')
    if policy['truth_basis'] not in ('reference','legacy_call_tp') or policy['jaccard_weighting'] not in ('patient_equal','cell_equal'):
        raise InputError('Scientific choices are pending: confirm truth_basis and jaccard_weighting in config')
    if type(policy['minimum_truth']) is not int or policy['minimum_truth']<0:raise InputError('minimum_truth must be nonnegative integer')
    if type(policy['workers']) is not int or not 1<=policy['workers']<=32:raise InputError('workers must be in [1,32]')
    if type(policy['max_cells']) is not int or not 1<=policy['max_cells']<=200:raise InputError('This validation slice permits at most 200 cells')
    if policy['missing_policy'] not in ('stop','record_missing'):raise InputError('Explicit missing_policy stop/record_missing required')
    if not isinstance(policy['callers'],list) or not policy['callers'] or any(not isinstance(v,str) for v in policy['callers']) or len(set(policy['callers']))!=len(policy['callers']):raise InputError('Unique expected caller list required')
    if set(policy['callers'])-{'Samtools','Freebayes','Strelka2','GATK','Varscan2','scAllele','Monovar','cellsnp-lite'}:raise InputError('Unsupported Smart-seq2 caller alias')
    cfg=load_config(resolve(spec['evaluation'],path.parent))
    cells=table(resolve(policy['cells_manifest'],path.parent));seen=set();pairs={}
    for c in cells:
        if not {'sample','cell','wes_id','bed'}<=c.keys() or any(not c[k] for k in ['sample','cell','wes_id','bed']):raise InputError('Cell manifest requires explicit sample, cell, wes_id and bed')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.+-]*',c['cell']):raise InputError('Unsafe cell identifier')
        if c['cell'] in seen:raise InputError('Duplicate or conflicting cell/patient mapping: '+c['cell'])
        seen.add(c['cell']);c['bed']=resolve(c['bed'],Path(resolve(policy['cells_manifest'],path.parent)).parent)
        pairs[c['cell']]=c
    if not cells or len(cells)>policy['max_cells']:raise InputError('Cell count outside configured validation cap')
    if cfg.get('bed'):raise InputError('Use explicit per-cell BED assignments, not a global BED')
    if cfg['backend']=='rtg' and (not cfg.get('fasta') or not cfg.get('sdf')):raise InputError('Explicit FASTA and SDF required')
    if not cfg['truths']:raise InputError('This Smart-seq2 slice requires patient-matched references')
    refs={r['reference_id'] for r in cfg['truths']}
    labels={'WES_hap_PASS3':'GATK-only','WES_GATK_FreeBayes_shared':'GATK+FreeBayes',**spec.get('reference_labels',{})}
    display=[labels.get(ref,ref) for ref in refs]
    if any(not isinstance(v,str) or not v for v in display) or len(set(display))!=len(display):raise InputError('Explicit unique nonempty reference display names required')
    for c in cells:
        rr=[r for r in cfg['truths'] if r['sample']==c['sample']]
        if {r['reference_id'] for r in rr}!=refs:raise InputError('Missing reference for patient '+c['sample'])
        if any(r.get('wes_id')!=c['wes_id'] or r.get('bed') for r in rr):raise InputError('Patient/WES mismatch or patient-level BED in truth row for '+c['cell'])
    missing=[]
    for row in cfg['calls']:
        if row['platform']!='Smart-seq2' or row['level']!='cell':raise InputError('Explicit Smart-seq2/cell metadata required')
        cell=row.get('cell')
        if cell not in pairs or row['unit']!=cell:raise InputError('Explicit unit=cell with cell-manifest mapping required')
        c=pairs[cell]
        if row['sample']!=c['sample'] or row.get('wes_id')!=c['wes_id'] or row.get('bed')!=c['bed']:raise InputError('Conflicting patient/WES/BED binding for '+cell)
        if row['caller'] not in policy['callers']:raise InputError('Unexpected caller '+row['caller'])
    for c in cells:
        for caller in policy['callers']:
            rr=[r for r in cfg['calls'] if r['unit']==c['cell'] and r['caller']==caller]
            if len(rr)!=1 or not Path(rr[0]['vcf']).is_file():missing.append({'sample':c['sample'],'cell':c['cell'],'caller':caller,'status':'Missing caller input'})
    for c in cells:
        if not Path(c['bed']).is_file():raise InputError('Missing per-cell BED '+c['bed'])
    if missing and policy['missing_policy']=='stop':raise InputError('Missing caller/cell combinations: '+str(missing[:8]))
    # Never infer a sample from a conflicting or multi-sample VCF header.
    for kind,rows in [('call',cfg['calls']),('reference',cfg['truths'])]:
        for row in rows:
            if not Path(row['vcf']).is_file():
                if kind=='call' and policy['missing_policy']=='record_missing':continue
                raise InputError('Missing configured VCF: '+row['vcf'])
            names=vcf_samples(row['vcf'])
            if len(names)!=1 or row.get('vcf_sample')!=names[0]:
                raise InputError('Ambiguous VCF sample columns or undeclared alias: '+row['vcf'])
            expected=row['cell'] if kind=='call' else row['wes_id']
            accessions=set(re.findall(r'(?:SRR|ERR|DRR)\d+',names[0]))
            if accessions and accessions!={expected}:
                raise InputError('VCF header accession conflicts with manifest: '+row['vcf'])
    return spec,cfg,cells,missing
