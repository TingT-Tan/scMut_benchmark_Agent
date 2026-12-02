"""Unified saved-result presentation, version 1.0.0. No evaluator or R calls."""
import argparse
import base64
import csv
import hashlib
import json
import shutil
import zipfile
from collections import defaultdict
from pathlib import Path
from .presentation import esc, DEFAULT_REFERENCE_LABELS

VERSION = '1.0.0'


def read_json(path):
    return json.loads(Path(path).read_text())


def read_tsv(path):
    if not Path(path).exists():
        return []
    with Path(path).open() as handle:
        return list(csv.DictReader(handle, delimiter='\t'))


def number(value, places=3):
    if value is None or value in ('', 'NA', 'None'):
        return 'NA'
    return f'{float(value):.{places}f}'


def display_table(rows, columns, pp=()):
    """Formatting only: no numeric coercion is written back to saved tables."""
    if not rows:
        return '<p>No saved records are available.</p>'
    head = ''.join('<th>'+esc(label)+'</th>' for key, label in columns)
    body = []
    for row in rows:
        cells = []
        for key, _ in columns:
            value = row.get(key)
            if key in pp:
                value = number(value, 1)
            elif isinstance(value, float):
                value = number(value)
            elif value is None:
                value = 'NA'
            cells.append('<td>'+esc(value)+'</td>')
        body.append('<tr>'+''.join(cells)+'</tr>')
    return '<div class="table-wrap"><table><thead><tr>'+head+'</tr></thead><tbody>'+''.join(body)+'</tbody></table></div>'


def fold(title, content, css=''):
    return '<details'+(' class="'+css+'"' if css else '')+'><summary>'+esc(title)+'</summary>'+content+'</details>'


def regions_description(cfg):
    rows = cfg['calls'] + cfg['truths']
    paths = [r.get('bed') or cfg.get('bed') for r in rows]
    distinct = set(p for p in paths if p)
    if not distinct:
        return 'No BED configured; supplied SNV record scope.'
    if not all(paths):
        return f'{len(distinct)} configured BED files; some inputs have no BED assignment.'
    by_patient = defaultdict(set)
    for row, path in zip(rows, paths):
        by_patient[row['sample']].add(path)
    if all(len(v) == 1 for v in by_patient.values()):
        return f'{len(distinct)} configured BED files; each patient’s assigned BED is shared by that patient’s cell-type units and references.'
    return f'{len(distinct)} configured BED files; assignments are retained in the technical record.'


def saved_checks(run, types, labels):
    """Merge only identical saved files and checking conditions; never rescan inputs."""
    grouped = {}
    mapping = []
    for ct in types:
        child = run/'cell_types'/ct
        cfg = read_json(child/'benchmark/config.json')
        inventory = read_json(child/'benchmark/inventory.json')
        old_checks = read_tsv(child/'tables/input_checks.tsv')
        items = [('call', i, row) for i, row in enumerate(cfg['calls'])]
        items += [('truth', i, row) for i, row in enumerate(cfg['truths'])]
        if len(items) != len(old_checks):
            raise ValueError('Saved input-check/config row correspondence is incomplete: '+ct)
        for (kind, index, row), saved in zip(items, old_checks):
            bed = row.get('bed') or cfg.get('bed')
            infos = [v for v in inventory if v['kind']==kind and v['index']==index and v['bed']==bed]
            if len(infos) != 1:
                raise ValueError('Ambiguous saved input-check conditions: '+ct+'/'+row['sample'])
            info = infos[0]
            conditions = {
                'row': {k:v for k,v in row.items() if k not in ('unit','cell_type')},
                'kind': kind,
                'inspection': {k:v for k,v in info.items() if k not in ('group','index')},
                'fasta': cfg.get('fasta'), 'sdf': cfg.get('sdf'),
                'filter': cfg['filter'], 'evaluation_mode': cfg['evaluation_mode'],
                'platform': '10x', 'level': 'celltype',
                'saved_check': saved,
            }
            key = json.dumps(conditions, sort_keys=True)
            if key not in grouped:
                naming = saved['Contig naming']
                unknown = saved['Declared assembly']=='Unknown' or 'Unconfirmed' in saved['Normalization status']
                alias = bool(info.get('selected_sample') and info['selected_sample'] != row['sample'])
                review = naming!='Compatible naming' or alias
                ref_checked = info.get('reference_bases_checked', False)
                mismatch = info.get('counts', {}).get('reference_mismatch', 0)
                ref_status = ('Confirmed: no recorded mismatch' if not mismatch else 'Needs review: recorded mismatch') if ref_checked else 'Unknown: not checked'
                name = row.get('caller') or labels.get(row['reference_id'], row['reference_id'])
                result = dict(saved)
                result.update({'Patient': row['sample'], 'Cell type': [], 'Caller or reference': name,
                               'Contig naming': 'Confirmed naming compatibility' if naming=='Compatible naming' else 'Needs review: saved naming notice',
                               'REF check': ref_status,
                               'Status': '; '.join(x for x, flag in [('Unknown information',unknown),('Needs review',review)] if flag) or 'Confirmed saved checks',
                               '_unknown': unknown, '_review': review, '_confirmed_naming':naming=='Compatible naming', '_confirmed_ref': ref_checked and not mismatch})
                grouped[key] = result
            grouped[key]['Cell type'].append(ct)
            mapping.append({'patient':row['sample'],'cell_type':ct,'label':row.get('caller') or row.get('reference_id'),
                            'file':row['vcf'],'conditions_sha256':hashlib.sha256(key.encode()).hexdigest()})
    rows = []
    for row in grouped.values():
        row['Cell type'] = ', '.join(sorted(set(row['Cell type'])))
        rows.append(row)
    return rows, mapping


def copy_saved(source, out):
    out.mkdir(parents=True, exist_ok=False)
    for name in ('benchmark', 'tables', 'cell_types', 'provenance'):
        src = source/name
        if src.is_dir():
            shutil.copytree(src, out/name, ignore=shutil.ignore_patterns('*.zip', 'report.html'))
    for name in ('pipeline_config.json', 'pipeline_outcome.json'):
        if (source/name).is_file():
            shutil.copy2(source/name, out/name)


def render(source, out, *, inplace=False):
    source, out = Path(source).resolve(), Path(out).resolve()
    if source != out:
        if out.exists():
            raise ValueError('Report output exists; select a new directory: '+str(out))
        if source in out.parents:
            raise ValueError('Use a sibling output directory, not a directory inside the source run')
        copy_saved(source, out)
    elif not inplace:
        raise ValueError('Saved-run re-render requires a new output directory')
    cfg = read_json(out/'benchmark/config.json')
    types = sorted({r['cell_type'] for r in cfg['calls']})
    labels = dict(DEFAULT_REFERENCE_LABELS)
    spec = read_json(out/'pipeline_config.json') if (out/'pipeline_config.json').exists() else {}
    labels.update(spec.get('reference_labels', {}))
    for r in cfg['truths']:
        labels.setdefault(r['reference_id'], r['reference_id'])
    checks, check_mapping = saved_checks(out, types, labels)
    findings = read_json(out/'benchmark/findings.json')
    patients = len({r['sample'] for r in cfg['calls']})
    units = len({(r['sample'],r['unit']) for r in cfg['calls']})
    refs = {r['reference_id'] for r in cfg['truths']}
    ref_order = [r for r in ('WES_hap_PASS3','WES_GATK_FreeBayes_shared') if r in refs] + sorted(refs-{'WES_hap_PASS3','WES_GATK_FreeBayes_shared'})
    nav = {ct:'cell-type-'+str(i+1) for i,ct in enumerate(types)}
    body = '<h1>10x cell-type benchmark</h1><h2>Analysis overview</h2>'
    overview = [{'Patient count':patients,'Cell type count':len(types),'Caller count':len({r['caller'] for r in cfg['calls']}),
                 'Patient × cell-type units':units,'Reference sets':'; '.join(labels[r] for r in ref_order) or 'None',
                 'Variant scope':'Biallelic SNV record-ALT'}]
    body += display_table(overview, [(k,k) for k in overview[0]])
    body += '<p>Metrics are summarized across patients separately within each cell type. Cell types from the same patient are paired evaluation units, not additional independent patients.</p>'
    body += '<p>Evaluation regions: '+esc(regions_description(cfg))+'</p>'
    body += '<h2>Input checks</h2>'
    errors = sum(f['severity']=='error' for f in findings)
    summary = [
        {'Category':'Blocking errors','Recorded outcome':str(errors)+' saved blocking errors.'},
        {'Category':'Confirmed compatibility','Recorded outcome':str(sum(r['_confirmed_ref'] for r in checks))+' saved REF-base checks have no recorded mismatches in the checked SNV scope; '+str(sum(r['_confirmed_naming'] for r in checks))+' naming checks are explicitly recorded as compatible.'},
        {'Category':'Information unknown','Recorded outcome':str(sum(r['_unknown'] for r in checks))+' input file/condition entries have unknown assembly or unconfirmed normalization information.'},
        {'Category':'Needs review','Recorded outcome':str(sum(r['_review'] for r in checks))+' input file/condition entries retain naming notices or declared sample/header aliases.'},
    ]
    body += display_table(summary,[('Category','Category'),('Recorded outcome','Recorded outcome')])
    body += '<p>Unknown indicates unavailable information, not incompatibility. Check categories can overlap; counts below describe input records before FILTER and region selection.</p>'
    columns = ['Patient','Cell type','Caller or reference','Declared assembly','Contig naming','Normalization status','REF check','SNV records','Indel records','Multiallelic records','Unsupported records','Status']
    body += fold('Complete input checks',display_table(checks,[(k,k+' (input)' if k.endswith('records') else k) for k in columns]))
    body += '<h2>Results by cell type</h2><nav aria-label="Cell types">'+ ' · '.join('<a href="#'+nav[ct]+'">'+esc(ct)+'</a>' for ct in types)+'</nav>'
    contexts = []
    used_images = []
    def image(child, stem, alt):
        path = child/'figures'/(stem+'.png')
        if not path.exists():
            return '<p>No saved '+esc(alt)+' figure is available.</p>'
        used_images.append(str(path.relative_to(out)))
        return '<img class="result-figure" alt="'+esc(alt)+'" src="data:image/png;base64,'+base64.b64encode(path.read_bytes()).decode()+'">'
    for ct in types:
        child = out/'cell_types'/ct
        data = read_json(child/'benchmark/results.json')
        counts = read_tsv(child/'tables/variant_counts.tsv')
        means = read_tsv(child/'tables/jaccard_mean.tsv')
        perf = [r for r in data['per_sample'] if r['mode']=='reference']
        contexts.append((ct,child,data))
        body += '<section id="'+nav[ct]+'"><h3>'+esc(ct)+'</h3><h4>Variant counts</h4>'
        body += image(child,'variant_counts',ct+' variant counts')
        if counts:
            n = [int(r['n']) for r in counts]
            body += '<p>Eligible unique SNV allele-record counts range from '+f'{min(n):,} to {max(n):,}'+' across patient/caller units.</p>'
        body += fold('Detailed variant counts',display_table(counts,[('Sample','Patient'),('tool','Caller'),('n','Unique allele records'),('unique_positions','Unique positions')]))
        body += '<h4>Caller concordance</h4>'
        valid = [r for r in means if r.get('jaccard') not in ('','None','NA',None)]
        if valid:
            body += image(child,'jaccard_mean',ct+' mean Jaccard')
            pair = max(valid,key=lambda r:float(r['jaccard']))
            body += '<p>'+esc(pair['caller_a'])+' and '+esc(pair['caller_b'])+' have mean Jaccard '+number(pair['jaccard'])+'. Pair means average defined within-patient Jaccards for this cell type.</p>'
        else:
            body += '<p>No defined caller-pair comparison is available.</p>'
        body += fold('Pairwise Jaccard and valid patient counts',display_table([{**r,'jaccard':None if r.get('jaccard') in ('','NA','None',None) else float(r['jaccard'])} for r in means],[('caller_a','Caller A'),('caller_b','Caller B'),('jaccard','Mean Jaccard'),('N','Valid patients')]))
        body += '<h4>Caller performance</h4>'
        if not perf:
            body += '<p>No matched reference performance results are available.</p>'
        for ref in ref_order:
            ss = [r for r in data['summaries'] if r['reference_id']==ref]
            if not ss:
                continue
            label = labels[ref]
            body += '<h5>'+esc(label)+'</h5>'
            body += image(child,label+'_PR',ct+' / '+label+' Precision–Recall')
            body += image(child,label+'_F1',ct+' / '+label+' F1')
            ranked = sorted([r for r in ss if r['f1_macro'] is not None],key=lambda r:(-r['f1_macro'],r['caller']))
            populations = [{(r['sample'],r['unit']) for r in perf if r['reference_id']==ref and r['caller']==s['caller'] and r['f1'] is not None} for s in ss]
            if len(ranked)>=2 and populations and all(p==populations[0] for p in populations):
                a,b = ranked[:2]
                body += '<p>Mean F1: '+esc(a['caller'])+' '+number(a['f1_macro'])+' and '+esc(b['caller'])+' '+number(b['f1_macro'])+'; numerical difference '+number(100*(a['f1_macro']-b['f1_macro']),1)+' percentage points.</p>'
            elif len(ranked)==1:
                body += '<p>'+esc(ranked[0]['caller'])+' has mean F1 '+number(ranked[0]['f1_macro'])+'.</p>'
            else:
                body += '<p>Caller coverage differs or metrics are missing; patient counts are listed below.</p>'
            body += display_table(ss,[('caller','Caller'),('samples','N'),('precision_macro','Precision'),('recall_macro','Recall'),('f1_macro','F1')])
            body += fold('Defined patient counts',display_table(ss,[('caller','Caller'),('precision_defined_units','Precision N'),('recall_defined_units','Recall N'),('f1_defined_units','F1 N')]))
            body += fold('Per-patient performance — '+label,display_table([r for r in perf if r['reference_id']==ref],[('sample','Patient'),('caller','Caller'),('tp_call','TP_call'),('tp_truth','TP_truth'),('fp','FP'),('fn','FN'),('precision','Precision'),('recall','Recall'),('f1','F1')]))
        body += '</section>'
    body += '<h2>Optional reference-set comparison</h2>'
    available = False
    for ct,child,data in contexts:
        sens = data['reference_sensitivity']
        if not sens:
            continue
        available = True
        contrasts = sorted({(r['reference_a'],r['reference_b']) for r in sens})
        text = '<p>Direction: '+esc('; '.join(labels.get(b,b)+' − '+labels.get(a,a) for a,b in contrasts))+'. Changes are percentage points.</p>'
        text += image(child,'reference_sensitivity',ct+' reference-set sensitivity')
        text += image(child,'reference_ranks',ct+' reference-set ranks')
        text += fold('Paired changes',display_table(sens,[('sample','Patient'),('caller','Caller'),('delta_precision_pp','ΔPrecision (pp)'),('delta_recall_pp','ΔRecall (pp)'),('delta_f1_pp','ΔF1 (pp)')],pp=('delta_precision_pp','delta_recall_pp','delta_f1_pp')))
        ranks = read_tsv(child/'tables/plot_ranks.tsv')
        paired = defaultdict(dict)
        for r in ranks:
            paired[r['Sample'],r['Tool']][r['Reference']] = r['Rank']
        rankrows = [{'Patient':s,'Caller':c,**v} for (s,c),v in sorted(paired.items())]
        text += fold('Per-patient reference ranks',display_table(rankrows,[('Patient','Patient'),('Caller','Caller')]+[(labels[r],labels[r]+' rank') for r in ref_order]))
        body += fold(ct,text,'reference-comparison')
    if not available:
        body += '<p>No saved paired reference-set comparisons are available.</p>'
    body += '<h2>Downloads and methods</h2><p><a download="report.html" href="report.html">Download HTML</a> · <a download href="downloads/all_results.zip">Download all results</a></p><ul>'
    for i,ct in enumerate(types):
        body += '<li><a download href="downloads/cell_type_'+str(i+1)+'.zip">'+esc(ct)+' results</a></li>'
    body += '</ul><p>This HTML includes its displayed images and basic navigation. Attachment links require the downloads/ folder beside report.html. When extracting the complete bundle, keep the downloaded all_results.zip in that folder to retain its complete-results link.</p>'
    versions = read_json(out/'benchmark/plan.json').get('versions',{})
    software = '; '.join(k+': '+str(versions[k]).splitlines()[0] for k in ('scmut-bench-agent','python','bcftools','rtg') if k in versions)
    r_session=(out/'cell_types'/types[0]/'provenance/R_session.txt').read_text().splitlines()
    if r_session:software += '; '+r_session[0]
    method = '<p>Precision = TP_call/(TP_call + FP); Recall = TP_truth/(TP_truth + FN); F1 is their harmonic mean. Each metric is computed per patient within a cell type, then defined values are averaged arithmetically. Missing values are excluded. N is the recorded patient count; defined metric counts are available in the folded tables. F1 boxplots order callers by median; summary tables show means.</p>'
    method += '<p>Unique biallelic SNV ALT records use record FILTER '+esc(cfg['filter'])+' and the configured BED assignments (0-based, half-open). GT and FORMAT FT are ignored. Reference matching uses the saved RTG site-only record-ALT workflow with --sample ALT,ALT and --squash-ploidy. Jaccard uses exact CHROM/POS/REF/ALT sets within each patient and cell type; defined patient-level Jaccards are averaged.</p>'
    if cfg['backend']!='rtg':
        method = method.replace('Reference matching uses the saved RTG site-only record-ALT workflow with --sample ALT,ALT and --squash-ploidy.', 'Reference matching uses the saved restricted exact SNV allele-set demonstration backend (snv-demo).')
    if 'WES_GATK_FreeBayes_shared' in refs:
        method += '<p>'+esc(labels['WES_GATK_FreeBayes_shared'])+' is the intersection of GATK and FreeBayes reference calls.</p>'
    statusfiles = [p for ct,child,_ in contexts for p in (child/'tables').glob('*_pairwise_status.txt')]
    if statusfiles and all(p.read_text().strip()!='Enabled' for p in statusfiles):
        counts = ', '.join(ct+': '+str(len({r['sample'] for r in cfg['calls'] if r['cell_type']==ct})) for ct in types)
        method += '<p>Paired significance testing was not enabled in this run. Patient counts by cell type are '+esc(counts)+'. The project activation rule requires complete caller pairing and at least six independent patients; this is a project display rule, not a universal statistical standard. Cell-type units do not increase the patient count.</p>'
    method += '<p>Scope excludes indels, multiallelic records and complex representations. Assembly, normalization and sample-header alias review states are retained from saved checks. No additional normalization was performed in the recorded evaluation.</p><p>'+esc(software)+'. Fixed R plotting version: '+esc((out/'cell_types'/types[0]/'provenance/plot_module_version.txt').read_text().splitlines()[0])+'. Full configuration, software records and source provenance accompany the downloads.</p>'
    body += fold('Methods and reproducibility',method)
    style = '<style>body{font:15px/1.5 Arial;max-width:1200px;margin:30px auto;padding:20px}table{border-collapse:collapse;font-size:12px}td,th{border:1px solid #ccd;padding:7px}details{margin:15px 0;padding:10px;border:1px solid #ccd}.table-wrap{overflow:auto}section{border-top:2px solid #ccd;margin-top:30px;scroll-margin-top:20px}h1,h2,h3,h4,h5{color:#15556c}h3{font-size:24px}h4{font-size:19px}h5{font-size:17px}.result-figure{max-width:100%;width:620px;height:auto}nav{margin:18px 0}</style>'
    (out/'report.html').write_text('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>10x cell-type benchmark</title>'+style+'</head><body>'+body+'</body></html>')
    provenance = out/'provenance'
    provenance.mkdir(exist_ok=True)
    (provenance/'report_render_record.txt').write_text('Saved-result renderer '+VERSION+'\nSource run: '+str(source)+'\nNo evaluator or R execution. Tables and figures copied byte-for-byte.\nInput-check correspondence and condition signatures:\n'+repr(check_mapping)+'\nEmbedded PNG sources:\n'+'\n'.join(used_images))
    shutil.copy2(__file__,provenance/'celltype_report.py')
    downloads = out/'downloads'
    downloads.mkdir(exist_ok=True)
    for i,ct in enumerate(types):
        with zipfile.ZipFile(downloads/('cell_type_'+str(i+1)+'.zip'),'w',zipfile.ZIP_DEFLATED) as archive:
            for path in (out/'cell_types'/ct).rglob('*'):
                if path.is_file() and path.suffix!='.zip' and path.name!='report.html':
                    archive.write(path,path.relative_to(out/'cell_types'/ct))
    complete = downloads/'all_results.zip'
    with zipfile.ZipFile(complete,'w',zipfile.ZIP_DEFLATED) as archive:
        for path in out.rglob('*'):
            if path.is_file() and path!=complete and (path.suffix!='.zip' or path.parent==downloads):
                archive.write(path,path.relative_to(out))
    return out/'report.html'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    print(render(args.source,args.out))

if __name__=='__main__':
    main()
