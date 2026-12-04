"""Deterministic descriptive facts and a bounded guard for explicit rank claims.

This guard is not a proof of arbitrary natural-language correctness. Reports use
only code-rendered fact IDs; chat additionally rejects recognized contradictions.
"""
import math, re

METRICS = ('precision', 'recall', 'f1')


def metric_ranks(rows, metric, populations):
    eligible = [r for r in rows if isinstance(r.get(metric), (float, int)) and math.isfinite(r[metric])]
    sets = [populations(r['caller'], metric) for r in rows]
    comparable = len(rows) >= 2 and bool(sets[0]) and all(s == sets[0] for s in sets)
    if not comparable or len(eligible) != len(rows):
        return {'applicable': False, 'reason': 'Equal nonempty defined populations are required', 'rows': []}
    return {'applicable': True, 'rows': [
        {'caller': r['caller'], 'value': r[metric],
         'rank': 1 + sum(o[metric] > r[metric] for o in eligible),
         'highest': r[metric] == max(o[metric] for o in eligible),
         'lowest': r[metric] == min(o[metric] for o in eligible),
         'defined_units': len(populations(r['caller'], metric))}
        for r in sorted(eligible, key=lambda r: (-r[metric], r['caller']))]}


def guard_rank_claims(message, evidence):
    """Reject common explicit English highest/lowest claims with known opposites."""
    if evidence and re.search(r'\bmechanistically\b|\bcaused by\b|consequence of being more conservative',message,re.I):
        raise ValueError('Mechanistic or causal explanations are not supplied by this benchmark evidence. Describe observed Precision/Recall and FP/FN differences without assigning a cause.')
    groups = [g for e in evidence for g in e.get('computed_comparisons', [])]
    callers = sorted({r['caller'] for g in groups for v in g.get('metric_ranks', {}).values() for r in v['rows']}, key=len, reverse=True)
    # Sentence-local only; Markdown table rows are not interpreted as prose claims.
    for sentence in re.split(r'(?<=[.!?])\s+|\n', message):
        # A local patient extreme is not a cohort-mean extreme.
        if re.search(r'\bP\d+(?:_cSCC)?\b|within (?:each|one|this|a) (?:individual )?patient',sentence,re.I) and not re.search(r'\bmean\b|\boverall\b|across .*patients',sentence,re.I):continue
        for caller in callers:
            patterns = [re.escape(caller) + r'\s+(?:has|had|is|shows|achieves|ranks|records)\s+(?:the\s+)?(highest|lowest|best|worst)\s+(?:mean\s+)?(precision|recall|f1)',
                        r'(highest|lowest|best|worst)\s+(?:mean\s+)?(precision|recall|f1)\s*(?:is|:|belongs to)\s*' + re.escape(caller)]
            for pattern in patterns:
                hit = re.search(pattern, sentence, re.I)
                if not hit:
                    continue
                extreme, metric = hit.group(1).lower(), hit.group(2).lower()
                refs = [g for g in groups if str(g['reference']).lower() in sentence.lower()]
                refs = refs or groups
                for g in refs:
                    ranks = g.get('metric_ranks', {}).get(metric, {})
                    row = next((r for r in ranks.get('rows', []) if r['caller'] == caller), None)
                    field = 'highest' if extreme in ('highest', 'best') else 'lowest'
                    if row is not None and not row[field]:
                        raise ValueError('Contradictory ' + metric + ' rank for ' + caller + ' under ' + g['reference'] + '. Use computed metric_ranks: ' + str(ranks['rows']))
    deltas = [r for e in evidence for r in e.get('reference_delta_facts', [])]
    directions={g.get('reference_delta_direction') for g in groups}|{r.get('direction') for r in deltas}
    for supplied in directions-{None}:
        if ' minus ' not in supplied:continue
        target,base=supplied.split(' minus ',1)
        reverse=re.escape(base)+r'\s*(?:−|minus|-)\s*'+re.escape(target)
        if re.search(reverse,message,re.I):
            raise ValueError('Reference-change reporting direction is '+supplied+', in percentage points; use returned paired deltas')
    for sentence in re.split(r'[;\n]', message):
        for row in deltas:
            if row['caller'].lower() not in sentence.lower():continue
            # Recognized explicit delta syntax only, not arbitrary prose or tables.
            for metric in METRICS:
                hit=re.search(r'(?:Δ|delta\s*)'+metric+r'\s*(?:is|=|:)\s*([+−-]?\d+(?:\.\d+)?)\s*(?:pp|percentage points)',sentence,re.I)
                expected=row.get('delta_'+metric+'_pp')
                if hit and expected is not None and abs(float(hit.group(1).replace('−','-'))-round(expected,1))>.051:
                    raise ValueError('Contradictory reference delta for '+row['caller']+' '+metric+'; '+str(row.get('direction','returned reference contrast'))+': '+str(expected)+' percentage points')
