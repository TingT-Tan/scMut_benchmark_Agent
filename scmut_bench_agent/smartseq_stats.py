"""Deterministic cell → patient → cohort summaries; no pooled-cell inference."""
import math
import statistics
from collections import defaultdict

METRICS = ('precision', 'recall', 'f1')
from .references import reference_ids, pair, pair_info


def finite(value):
    return value is not None and math.isfinite(value)


def mean(values):
    values = [v for v in values if finite(v)]
    return sum(values)/len(values) if values else None


def truth_size(row, policy):
    if policy['truth_basis']=='reference':
        return row['tp_truth']+row['fn']
    if policy['truth_basis']=='legacy_call_tp':
        return row['tp_call']+row['fn']
    raise ValueError('Unconfirmed truth_basis')


def eligible(row, policy):
    return truth_size(row, policy) >= policy['minimum_truth']


def performance(rows, policy):
    """Preserve raw rows and eligibility. Average finite cells within patients first."""
    annotated = [{**r,'included':eligible(r,policy),'truth_filter_count':truth_size(r,policy),'eligibility_reason':'included' if eligible(r,policy) else 'below_truth_count_threshold'} for r in rows]
    groups = defaultdict(list)
    for r in annotated:
        groups[r['sample'],r['caller'],r['reference_id']].append(r)
    patients = []
    for (patient,caller,ref),raw in sorted(groups.items()):
        included = [r for r in raw if r['included']]
        row = {'sample':patient,'caller':caller,'reference_id':ref,'evaluated_cells':len(raw),'included_cells':len(included)}
        for m in METRICS:
            values = [r[m] for r in included if finite(r[m])]
            row[m] = mean(values)
            row[m+'_defined_cells'] = len(values)
        patients.append(row)
    groups = defaultdict(list)
    for r in patients:
        groups[r['caller'],r['reference_id']].append(r)
    summaries = []
    for (caller,ref),rr in sorted(groups.items()):
        row = {'caller':caller,'reference_id':ref,'patients':len(rr),'evaluated_cells':sum(r['evaluated_cells'] for r in rr),'included_cells':sum(r['included_cells'] for r in rr)}
        for m in METRICS:
            vals = [r[m] for r in rr if finite(r[m])]
            row[m] = mean(vals)
            row[m+'_defined_patients'] = len(vals)
        summaries.append(row)
    ranking = []
    for ref in sorted({r['reference_id'] for r in annotated}):
        callers = sorted(policy.get('callers') or {r['caller'] for r in annotated if r['reference_id']==ref})
        pops = [{(r['sample'],r['unit']) for r in annotated if r['reference_id']==ref and r['caller']==c and r['included'] and finite(r['f1'])} for c in callers]
        evaluated=[{(r['sample'],r['unit']) for r in annotated if r['reference_id']==ref and r['caller']==c} for c in callers]
        same_evaluations=bool(evaluated) and all(p==evaluated[0] for p in evaluated)
        ranking.append({'reference_id':ref,'ranking_applicable':same_evaluations and len(pops)>=2 and bool(pops[0]) and all(p==pops[0] for p in pops)})
    return {'per_cell':annotated,'per_patient':patients,'summaries':summaries,'ranking_checks':ranking}


def variant_counts(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r['sample'],r['caller']].append(r['n'])
    patients = [{'sample':p,'caller':c,'mean_n':mean(v),'sd_n':statistics.stdev(v) if len(v)>1 else None,'n_cells':len(v)} for (p,c),v in sorted(groups.items())]
    groups = defaultdict(list)
    for r in patients:
        groups[r['caller']].append(r['mean_n'])
    summary = [{'caller':c,'mean_variant':mean(v),'sd_variant':statistics.stdev(v) if len(v)>1 else None,'patients':len(v)} for c,v in sorted(groups.items())]
    return patients,summary


def concordance(rows, weighting):
    rows=[{**r,'caller_a':min(r['caller_a'],r['caller_b']),'caller_b':max(r['caller_a'],r['caller_b'])} for r in rows]
    groups = defaultdict(list)
    for r in rows:
        groups[r['sample'],r['caller_a'],r['caller_b']].append(r)
    patients = []
    for (p,a,b),rr in sorted(groups.items()):
        vv = [r['jaccard'] for r in rr if finite(r['jaccard'])]
        patients.append({'sample':p,'caller_a':a,'caller_b':b,'jaccard':mean(vv),'defined_cells':len(vv),'evaluated_cells':len(rr)})
    groups = defaultdict(list)
    for r in patients:
        groups[r['caller_a'],r['caller_b']].append(r)
    summary = []
    for (a,b),rr in sorted(groups.items()):
        if weighting=='patient_equal':
            value = mean([r['jaccard'] for r in rr])
        elif weighting=='cell_equal':
            value = mean([r['jaccard'] for r in rows if r['caller_a']==a and r['caller_b']==b])
        else:
            raise ValueError('Unconfirmed Jaccard weighting')
        summary.append({'caller_a':a,'caller_b':b,'jaccard':value,'defined_patients':sum(finite(r['jaccard']) for r in rr),'defined_cells':sum(r['defined_cells'] for r in rr),'weighting':weighting})
    return patients,summary


def reference_comparison(rows, policy):
    index = {(r['sample'],r['unit'],r['caller'],r['reference_id']):r for r in rows}
    ref_pair=pair(policy.get('reference_order',reference_ids(rows)))
    paired = []
    for r in rows:
        if not ref_pair or r['reference_id']!=ref_pair[0]:
            continue
        s = index.get((r['sample'],r['unit'],r['caller'],ref_pair[1]))
        if s is not None and eligible(r,policy) and eligible(s,policy):
            paired_row = {'sample':r['sample'],'cell':r['unit'],'caller':r['caller'],**pair_info(ref_pair)}
            for m in METRICS:
                valid = finite(r[m]) and finite(s[m])
                paired_row[m+'_base'] = r[m] if valid else None
                paired_row[m+'_intersection'] = s[m] if valid else None
            paired.append(paired_row)
    groups = defaultdict(list)
    for r in paired:
        groups[r['sample'],r['caller']].append(r)
    patients = []
    for (p,c),rr in sorted(groups.items()):
        r = {'sample':p,'caller':c,'paired_cells':len(rr),**pair_info(ref_pair)}
        for m in METRICS:
            r[m+'_base'] = mean([v[m+'_base'] for v in rr])
            r[m+'_intersection'] = mean([v[m+'_intersection'] for v in rr])
            r[m+'_defined_cells'] = sum(finite(v[m+'_base']) for v in rr)
            r['delta_'+m+'_pp'] = 100*(r[m+'_intersection']-r[m+'_base']) if r[m+'_base'] is not None else None
        patients.append(r)
    return paired,patients


def describe(rows, concordance_rows, count_rows, policy):
    result = performance(rows,policy)
    result['patient_counts'],result['count_summary'] = variant_counts(count_rows)
    result['patient_concordance'],result['concordance_summary'] = concordance(concordance_rows,policy['jaccard_weighting'])
    result['paired_cells'],result['reference_sensitivity'] = reference_comparison(rows,policy)
    return result
