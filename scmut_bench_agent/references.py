"""Reference identifiers and ordered contrasts from declared metadata, never filenames."""
import json
from pathlib import Path


def reference_ids(rows):
    return list(dict.fromkeys(r['reference_id'] if isinstance(r,dict) else r
                             for r in rows if not isinstance(r,dict) or r.get('reference_id')))


def reference_order(rows, declared=()):
    present=reference_ids(rows)
    return [r for r in reference_ids(declared) if r in present]+[r for r in present if r not in reference_ids(declared)]


def run_order(run, rows):
    config=Path(run)/'benchmark/config.json'
    if config.is_file():
        declared=json.loads(config.read_text()).get('truths',[])
        return reference_order(rows,declared)
    return reference_ids(rows)


def labels_for(refs, overrides=None):
    # Existing explicitly configured labels stay supported; identity is the default.
    return {r:(overrides or {}).get(r,r) for r in reference_ids(refs)}


def pair(refs):
    refs=reference_ids(refs)
    return tuple(refs) if len(refs)==2 else None


def direction(ref_pair, labels=None):
    if not ref_pair:return None
    a,b=ref_pair;labels=labels or {}
    return labels.get(b,b)+' minus '+labels.get(a,a)


def pair_info(ref_pair, labels=None):
    return {'reference_a':ref_pair[0] if ref_pair else None,
            'reference_b':ref_pair[1] if ref_pair else None,
            'direction':direction(ref_pair,labels),
            'reference_pair_applicable':bool(ref_pair),
            'reference_pair_rule':'Second selected reference minus first; otherwise manifest declaration order. Select exactly two references for a paired contrast.'}
