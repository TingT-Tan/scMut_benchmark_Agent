"""Read-only no-truth fallback: stored counts/pairs, never accuracy metrics."""
import csv,hashlib,json
from pathlib import Path

class StoredConcordance:
    def __init__(self,run):
        self.run=Path(run);self.source=self.run/'benchmark/results.json';self.data=json.loads(self.source.read_text());self.source_hash=hashlib.sha256(self.source.read_bytes()).hexdigest();self.rows=self.data['per_sample'];self.scope={'samples':sorted({r['sample'] for r in self.rows}),'callers':sorted({r['caller'] for r in self.rows})};self.available=json.loads(json.dumps(self.scope));self.evidence={};self.plans={}
    def call(self,name,args):
        if name=='select_scope':
            if set(args)-set(self.scope):raise ValueError('No-truth scope supports samples/callers only')
            new={**self.scope,**args}
            if any(not v or set(v)-set(self.available[k]) for k,v in new.items()):raise ValueError('Unknown/empty no-truth scope')
            self.scope=new;value={'selection_updated':True}
        elif name=='inspect_scope':value={'available':self.available,'accuracy_metrics':'not_applicable','limitations':'No truth set; only saved variant counts and allele agreement. Supplementary no-truth plotting remains CLI-only.'}
        elif name=='query_results':value={'counts':[{'sample':r['sample'],'caller':r['caller'],'eligible_calls':r.get('eligible_calls')} for r in self.rows if r['sample'] in self.scope['samples'] and r['caller'] in self.scope['callers']],'accuracy_metrics':'not_applicable'}
        elif name=='query_concordance':value={'per_sample':[r for r in self.data['concordance'] if r['sample'] in self.scope['samples'] and r['caller_a'] in self.scope['callers'] and r['caller_b'] in self.scope['callers']],'aggregation':'Stored per-sample Jaccard only; no new filtered aggregation computed','accuracy_metrics':'not_applicable'}
        else:raise ValueError('This no-truth run exposes counts and stored pairwise agreement only; no performance/summary/plot execution tool')
        eid='E'+str(len(self.evidence)+1);result={'evidence_id':eid,'source':str(self.source),'source_sha256':self.source_hash,'scope':self.scope,**value};self.evidence[eid]=result;return result
