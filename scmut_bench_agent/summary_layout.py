"""Place evidence-bound captions below existing PNGs; never evaluate or draw.

Older global model selections can omit a cell type. The display policy reuses
that model's complete observed tool catalog to fill each applicable panel. The
original model selection and every display addition remain in provenance.
"""
import base64,csv,hashlib,html,json,re
from collections import defaultdict
from datetime import datetime,timezone
from html.parser import HTMLParser
from pathlib import Path

VERSION='1.1.0'


def strip_summary(text):
    text=re.sub(r'<section\b(?=[^>]*\bid=[\"\']assisted-summary[\"\'])[^>]*>.*?</section>', '',text,flags=re.S)
    text=re.sub(r'<p\b(?=[^>]*\bclass=[\"\']report-explanation[\"\'])[^>]*>.*?</p>', '',text,flags=re.S)
    text=re.sub(r'<details\b(?=[^>]*\bid=[\"\']summary-provenance[\"\'])[^>]*>.*?</details>', '',text,flags=re.S)
    return text


def facts_for(catalog,section,ct):
    return [f for f in catalog['facts'] if f['section']==section and f['values'].get('stratum',f['values'].get('cell_type'))==ct]


def captions(bundle):
    """Use existing table values only; formatting/selection do not alter metrics."""
    cat=bundle['catalog'];inputs={x['tool']:x['result'] for x in cat['inputs']};query=inputs['query_results']
    rows=query.get('summaries',query.get('summary',[]))
    labels={}
    # References are explicitly recorded in the catalog, never inferred from filenames.
    for f in cat['facts']:
        value=f['values']
        if f['section']=='performance' and value.get('reference'):
            data=value.get('rows',[]) or [value.get('row',{})]
            for row in data:
                if row.get('reference_id'):labels[row['reference_id']]=value['reference']
    groups=defaultdict(list)
    for r in rows:
        ref=r.get('reference',labels.get(r.get('reference_id'),r.get('reference_id')))
        groups[r.get('cell_type'),ref].append(r)
    output={}
    def add(role,ct,ref,text,facts,values):
        key=(role,ct,ref);ident='C'+str(len(output)+1)
        output[key]={'id':ident,'role':role,'cell_type':ct,'reference':ref,'text':text,'catalog_fact_ids':[f['id'] for f in facts],'evidence_ids':sorted({e for f in facts for e in f['evidence_ids']} or {query['evidence_id']}),'values':values}
    for (ct,ref),rr in groups.items():
        fs=[f for f in facts_for(cat,'performance',ct) if f['values'].get('reference')==ref]
        comparable=not any(f['values'].get('ranking_applicable') is False for f in fs)
        valid=[r for r in rr if all(r.get(m) is not None for m in ('precision','recall','f1'))]
        if comparable and valid:
            recall=sorted(valid,key=lambda r:(-r['recall'],r['caller']))[0]
            precision=sorted(valid,key=lambda r:(-r['precision'],r['caller']))[0]
            if recall['caller']!=precision['caller']:
                text=f"{recall['caller']} has Recall {recall['recall']:.3f} with Precision {recall['precision']:.3f}, whereas {precision['caller']} has Precision {precision['precision']:.3f} with Recall {precision['recall']:.3f}."
            else:
                text=f"{precision['caller']} has mean Precision {precision['precision']:.3f} and Recall {precision['recall']:.3f} in this reference-specific scope."
            add('precision_recall',ct,ref,text,fs,{'recall_row':recall,'precision_row':precision})
            ordered=sorted(valid,key=lambda r:(-r['f1'],r['caller']))[:2]
            text='Mean F1 is '+' and '.join(f"{r['f1']:.3f} for {r['caller']}" for r in ordered)+'.'
            add('f1',ct,ref,text,fs,{'rows':ordered})
        elif fs:
            add('precision_recall',ct,ref,'Caller coverage or defined evaluation populations differ; the reference-specific results are listed separately.',fs,{'rows':rr})
    types=cat['scope'].get('cell_types') or [None]
    for ct in types:
        ff=facts_for(cat,'variant_counts',ct)
        if ff:
            f=ff[0];r=f['values']['row']
            prefix='Patient-weighted mean eligible SNV allele count' if cat['level']=='smartseq' else 'Mean eligible SNV allele count'
            add('variant_counts',ct,None,f"{prefix} is {r['mean_variant']:,.0f} for {r['caller']}.",[f],f['values'])
        ff=facts_for(cat,'concordance',ct)
        if ff:
            f=ff[0];r=f['values'];v=r.get('jaccard',r.get('mean_jaccard'));n=r.get('defined_patients',r.get('valid_samples'))
            tail=f' across {n} valid patients' if n is not None else ''
            add('concordance',ct,None,f"Mean Jaccard for {r['caller_a']} and {r['caller_b']} is {v:.3f}{tail}.",[f],r)
        ff=facts_for(cat,'reference_sensitivity',ct)
        deltas=[f for f in ff if 'delta_pp' in f['values']]
        if deltas:
            selected=set(bundle['selection']['reference_sensitivity']);chosen=next((f for f in deltas if f['id'] in selected),None)
            if chosen is None:
                # Prefer an already represented Recall/Precision contrast, not a new metric.
                names=[c['values']['recall_row']['caller'] for key,c in output.items() if key[0]=='precision_recall' and key[1]==ct and 'recall_row' in c['values']]
                chosen=next((f for f in deltas if f['values']['caller'] in names),deltas[0])
            v=chosen['values'];delta=v['delta_pp']
            # Preserve explicit reference labels from the already computed fact text.
            direction=chosen['text'].split(': ',1)[1].split(' changes mean ',1)[0]
            text=f"{direction}: {v['caller']} changes Precision by {delta['precision']:+.1f}, Recall by {delta['recall']:+.1f} and F1 by {delta['f1']:+.1f} percentage points across {v['paired_patients']} paired patients."
            counts=v.get('metric_defined_patients',{})
            if counts and len(set(counts.values()))>1:
                text+=' Valid patient counts are '+', '.join(k.title()+' '+str(counts[k]) for k in ('precision','recall','f1'))+'.'
            add('reference_delta',ct,None,text,[chosen],v)
        stable=[f for f in ff if 'rank_base' in f['values']]
        if stable:
            f=stable[0];text=f['text']
            if ct and text.startswith(ct+': '):text=text[len(ct)+2:]
            add('reference_ranks',ct,None,text,[f],f['values'])
    return output


class Images(HTMLParser):
    def __init__(self,text):
        super().__init__(convert_charrefs=True);self.text=text;self.offsets=[0];self.images=[]
        self.offsets.extend(m.end() for m in re.finditer('\n',text))
    def handle_starttag(self,tag,attrs):
        if tag!='img':return
        pos=self.getpos();start=self.offsets[pos[0]-1]+pos[1]
        self.images.append((start,start+len(self.get_starttag_text()),dict(attrs)))


def image_catalog(out,bundle):
    out=Path(out);cat=bundle['catalog'];types=cat['scope'].get('cell_types') or []
    refs={r.get('reference',r.get('reference_id')) for x in cat['inputs'] if x['tool']=='query_results' for r in x['result'].get('summary',[])}
    refs.update(f['values']['reference'] for f in cat['facts'] if f['section']=='performance' and f['values'].get('reference'))
    numbered={}
    p=out/'tables/plot_reference_labels.tsv'
    if p.exists():numbered={str(i):r['label'] for i,r in enumerate(csv.DictReader(p.open(),delimiter='\t'),1)}
    result=defaultdict(list)
    for p in out.rglob('*.png'):
        parts=p.relative_to(out).parts
        if 'analyses' in parts or 'per_sample' in parts or 'figures' not in parts:continue
        ct=parts[1] if parts[0]=='cell_types' and parts[1] in types else None
        stem=p.stem;role=None;ref=None
        if stem in ('variant_counts','variant_counts_summary'):role='variant_counts'
        elif stem=='jaccard_mean':role='concordance'
        elif stem in ('reference_sensitivity','reference_F1_change'):role='reference_delta'
        elif stem=='reference_ranks':role='reference_ranks'
        else:
            for name in refs:
                if stem==name+'_PR':role='precision_recall';ref=name
                elif stem==name+'_F1':role='f1';ref=name
            m=re.fullmatch(r'reference_(\d+)_(PR|F1)',stem)
            if m and m[1] in numbered:role='precision_recall' if m[2]=='PR' else 'f1';ref=numbered[m[1]]
        if role:result[hashlib.sha256(p.read_bytes()).hexdigest()].append({'key':(role,ct,ref),'figure':str(p.relative_to(out))})
    return result


def full_figure_scope(out,bundle,ct,ref):
    """Never attach a filtered interpretation to a full-population figure."""
    data=json.loads((Path(out)/'benchmark/results.json').read_text());rows=data.get('per_sample',[]);scope=bundle['catalog']['scope']
    rr=[r for r in rows if ct is None or r.get('cell_type')==ct]
    if not rr:return False
    patients=set(scope.get('patients',scope.get('samples',[])))
    if not {r['sample'] for r in rr}<=patients or not {r['caller'] for r in rr}<=set(scope['callers']):return False
    if bundle['catalog']['level']=='smartseq' and scope.get('cells') is not None and not {r['unit'] for r in rr}<=set(scope['cells']):return False
    if ct is not None and ct not in scope.get('cell_types',[]):return False
    if ref is not None and ref not in scope['references']:return False
    return True


def apply(out,bundle,footer):
    out=Path(out);path=out/'report.html';text=strip_summary(path.read_text());parser=Images(text);parser.feed(text)
    choices=captions(bundle);assets=image_catalog(out,bundle);changes=[];placed=[];moved_methods=[];used=set()
    for start,end,attrs in parser.images:
        src=attrs.get('src','')
        if not src.startswith('data:image/png;base64,'):continue
        digest=hashlib.sha256(base64.b64decode(src.split(',',1)[1],validate=True)).hexdigest()
        matches=[a for a in assets.get(digest,[]) if a['key'] in choices]
        if len(matches)>1:raise ValueError('Ambiguous figure evidence mapping')
        if not matches:continue
        asset=matches[0];key=asset['key'];role,ct,ref=key
        if not full_figure_scope(out,bundle,ct,ref):continue
        caption=dict(choices[key]);ids=[caption['id']];messages=[caption['text']];used.add(key)
        if role=='reference_delta' and ('reference_ranks',ct,None) in choices and not any(a['key']==('reference_ranks',ct,None) for aa in assets.values() for a in aa):
            other=choices['reference_ranks',ct,None];messages.append(other['text']);ids.append(other['id']);used.add(('reference_ranks',ct,None))
        paragraph='<p class="report-explanation" data-role="'+role+'" data-cell-type="'+html.escape(ct or '',quote=True)+'" data-reference="'+html.escape(ref or '',quote=True)+'">'+' '.join(html.escape(s) for s in messages)+' '+''.join('<a href="#evidence-'+i+'">['+i+']</a> ' for i in ids)+'</p>'
        # Replace old findings; retain unchanged plot-method text in the evidence fold.
        following=re.match(r'\s*<p\b[^>]*>(.*?)</p>',text[end:],re.S)
        stop=end
        if following:
            plain=html.unescape(re.sub('<[^>]+>','',following[1]))
            if plain.startswith(('Bars show','Aggregation:','Direction:')):moved_methods.append({'figure':asset['figure'],'text':plain})
            stop=end+following.end()
        changes.append((end,stop,paragraph));placed.append({**caption,'figure':asset['figure'],'rendered_text':messages,'citations':ids})
    for start,end,replacement in sorted(changes,reverse=True):text=text[:start]+replacement+text[end:]
    if not placed and choices:
        # A narrower chat selection must remain separate from primary all-sample plots.
        from .saved_report import scope_table
        fallback='<details><summary>Selected-scope interpretation</summary>'+scope_table(bundle['catalog']['scope'])+'<p>This selection is separate from the primary figure scope.</p>'
        for caption in choices.values():
            fallback+='<p>'+html.escape(caption['text'])+' <a href="#evidence-'+caption['id']+'">['+caption['id']+']</a></p>'
        text=text.replace('</html>',fallback+'</details></html>')
    evidence=[]
    for c in choices.values():
        if not placed or c['id'] in {i for p in placed for i in p['citations']}:
            evidence.append('<p id="evidence-'+c['id']+'">'+c['id']+': '+html.escape(', '.join(c['catalog_fact_ids'])+'; '+', '.join(c['evidence_ids']))+'.</p>')
    method_text=''.join('<p>'+html.escape(item['text'])+'</p>' for item in moved_methods)
    footer=footer.replace('<!-- PANEL_EVIDENCE -->',''.join(evidence)+method_text)
    text=text.replace('</html>',footer+'</html>');path.write_text(text)
    model_ids={x for ids in bundle['selection'].values() for x in ids}
    record={'layout_version':VERSION,'rendered_at':datetime.now(timezone.utc).isoformat(),'policy':'One or two sentences per figure; Precision/Recall contrast and paired-reference stability; complete each cell-type panel from the existing tool catalog. No model call, new statistical calculation or drawing.','original_model':bundle.get('model'),'original_model_time':bundle['generated_at'],'model_selection':bundle['selection'],'scope':bundle['catalog']['scope'],'source_sha256':bundle['catalog']['source_sha256'],'panels':placed,'unchanged_plot_methods_moved_to_fold':moved_methods,'coverage_completion_fact_ids':sorted({fid for p in placed for fid in p['catalog_fact_ids']} - model_ids)}
    (out/'provenance/summary_layout.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
    return record
