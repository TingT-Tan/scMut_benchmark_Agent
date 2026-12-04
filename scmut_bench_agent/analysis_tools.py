"""Run-bound descriptive tools and approved execution of fixed R functions."""
import csv, hashlib, html, json, math, shutil, subprocess, uuid, time
from pathlib import Path
from collections import defaultdict
from .references import run_order, labels_for, pair, pair_info, direction
FILTER_PROPERTIES = {k: {'type': 'array', 'items': {'type': 'string'}} for k in ['samples', 'callers', 'references', 'cell_types']}

def spec(name, description, properties=None, required=None):
    return {'type': 'function', 'name': name, 'description': description, 'inputSchema': {'type': 'object', 'properties': properties or {}, 'required': required or [], 'additionalProperties': False}}
TOOLS = [spec('inspect_scope', 'Inspect run metadata, available samples/callers/references and saved input findings. No raw VCF or full report is sent.'), spec('select_scope', 'Update conversation selection atomically; omitted fields retain previous selection. Exact labels or unique short sample aliases.', FILTER_PROPERTIES), spec('query_results', 'Read per-sample Precision/Recall/F1, TP_call/TP_truth/FP/FN and eligible variant counts. Keep selection; returns effective denominators and ranking eligibility.'), spec('compare_results', 'Describe caller tradeoffs, sample-specific contributions or paired reference deltas. All values calculated from saved per-sample results, no causal inference.', {'dimension': {'type': 'string', 'enum': ['callers', 'samples', 'references', 'cell_types']}}, ['dimension']), spec('query_concordance', 'Read matching caller pairs from saved Jaccard results and calculate defined-sample pair means.'), spec('propose_analysis', 'Propose new fixed-R figures/report. Does not execute. User must confirm via trusted /confirm command. Each operation runs on the frozen selected samples/callers/references.', {'operations': {'type': 'array', 'items': {'type': 'string', 'enum': ['plot_precision_recall', 'plot_f1', 'plot_jaccard', 'plot_reference_sensitivity', 'write_report']}}, 'reason': {'type': 'string'}}, ['operations', 'reason']), spec('execute_plan', 'Execute exactly one user-confirmed immutable plan; cannot approve plans or change scope/operations.', {'plan_id': {'type': 'string'}}, ['plan_id']), spec('finish', 'Mark evidence-based completion, ask a specific clarification, or explain insufficient evidence. Call before final response.', {'kind': {'type': 'string', 'enum': ['answer', 'informational', 'clarify', 'insufficient', 'await_confirmation']}, 'message': {'type': 'string'}, 'evidence_ids': {'type': 'array', 'items': {'type': 'string'}}}, ['kind', 'message', 'evidence_ids'])]

class AnalysisTools:

    def __init__(self, run, session, rscript):
        self.run = Path(run).resolve()
        self.session = Path(session)
        self.rscript = rscript
        self.source = self.run / 'benchmark/results.json'
        if not self.source.is_file():
            self.source = self.run / 'results.json'
        self.data = json.loads(self.source.read_text())
        self.source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.rows = [r for r in self.data.get('per_sample', []) if r.get('mode') == 'reference']
        if any(r.get('level')=='celltype' and (not r.get('cell_type') or r.get('unit')!=r['cell_type']) for r in self.rows):
            raise ValueError('Explicit cell_type metadata with unit equal to cell_type is required; do not infer it from filenames or arbitrary unit IDs')
        strata = {(r.get('platform'), r.get('level'), r.get('evaluation_mode')) for r in self.rows}
        if len(strata) > 1:
            raise ValueError('This minimal agent requires a single platform/level/evaluation scope; select a homogeneous run.')
        keys = [(r['sample'], r.get('unit'), r['caller'], r['reference_id']) for r in self.rows]
        if len(keys) != len(set(keys)):
            raise ValueError('Duplicate sample/unit/caller/reference rows; resolve upstream before analysis')
        if not self.rows:
            raise ValueError('This minimal analysis agent requires existing reference performance results; no-truth orchestration remains unsupported.')
        self.labels = labels_for(run_order(self.run,self.rows))
        config = self.run / 'pipeline_config.json'
        if config.exists():
            self.labels=labels_for(run_order(self.run,self.rows),json.loads(config.read_text()).get('reference_labels', {}))
        self.scope = {'samples': sorted({r['sample'] for r in self.rows}), 'callers': sorted({r['caller'] for r in self.rows}), 'references': [self.labels.get(r, r) for r in run_order(self.run,self.rows)]}
        self.scope['cell_types'] = sorted({self.cell_type(r) for r in self.rows if self.cell_type(r) is not None})
        self.available = json.loads(json.dumps(self.scope))
        self.evidence = {}
        self.plans = {}
        self.finished = None

    def reference_pair(self, scope=None):
        s=scope or self.scope
        selected={r['reference_id'] for r in self.selected(s)}
        inverse={v:k for k,v in self.labels.items()}
        return pair([inverse.get(r,r) for r in s['references'] if inverse.get(r,r) in selected])

    @staticmethod
    def cell_type(row):
        return row.get('cell_type') if row.get('level')=='celltype' else None

    def type_selected(self, row, scope):
        return not self.available['cell_types'] or self.cell_type(row) in scope['cell_types']

    def selected(self, scope=None):
        s = scope or self.scope
        return [r for r in self.rows if self.type_selected(r,s) and r['sample'] in s['samples'] and r['caller'] in s['callers'] and (self.labels.get(r['reference_id'], r['reference_id']) in s['references'])]

    def envelope(self, result):
        ident = 'E' + str(len(self.evidence) + 1)
        obj = {'evidence_id': ident, 'run_id': self.run.name, 'scope': json.loads(json.dumps(self.scope)), 'source': str(self.source), 'source_sha256': self.source_hash, 'valid_samples': len({r['sample'] for r in self.selected()}), 'valid_units':len({(r['sample'],r.get('unit')) for r in self.selected()}), 'limitations': ['Biallelic SNV record-ALT only', 'Descriptive results relative to supplied reference', 'No depth/VAF/annotation or causal evidence supplied'], **result}
        self.evidence[ident] = obj
        return obj

    def summaries(self, rows):
        groups = defaultdict(list)
        for r in rows:
            groups[self.cell_type(r), r['reference_id'], r['caller']].append(r)
        output = []
        for (ct, ref, caller), rr in sorted(groups.items()):
            out = {'reference': self.labels.get(ref, ref), 'caller': caller, 'samples': sorted({r['sample'] for r in rr}), 'N': len({r['sample'] for r in rr})}
            if ct is not None:out['cell_type']=ct
            for m in ['precision', 'recall', 'f1']:
                vals = [r[m] for r in rr if r.get(m) is not None and math.isfinite(r[m])]
                out[m] = sum(vals) / len(vals) if vals else None
                out[m + '_defined_n'] = len(vals)
            output.append(out)
        return output

    def type_differences(self, rows):
        """Within-patient comparisons only; no independence or inference implied."""
        from itertools import combinations
        groups=defaultdict(dict)
        for r in rows:
            if self.cell_type(r) is not None:
                groups[r['sample'],r['caller'],r['reference_id']][self.cell_type(r)]=r
        output=[]
        for (sample,caller,ref),types in sorted(groups.items()):
            for a,b in combinations(sorted(types),2):
                first,second=types[a],types[b]
                output.append({'sample':sample,'caller':caller,'reference':self.labels.get(ref,ref),'cell_type_a':a,'cell_type_b':b,'direction':a+' minus '+b,**{'delta_'+m+'_pp':None if first.get(m) is None or second.get(m) is None else 100*(first[m]-second[m]) for m in ['precision','recall','f1']}})
        return output

    def call(self, name, args):
        definition = next((x for x in TOOLS if x['name'] == name), None)
        if not definition or not isinstance(args, dict):
            raise ValueError('Unregistered tool or non-object arguments')
        schema = definition['inputSchema']
        if set(args) - set(schema['properties']) or set(schema['required']) - set(args):
            raise ValueError('Invalid registered arguments')
        for key, value in args.items():
            prop = schema['properties'][key]
            if prop['type'] == 'string' and (not isinstance(value, str)):
                raise ValueError('Expected string: ' + key)
            if prop['type'] == 'array' and (not isinstance(value, list) or any((not isinstance(v, str) for v in value))):
                raise ValueError('Expected string list: ' + key)
            if 'enum' in prop and value not in prop['enum']:
                raise ValueError('Invalid enum: ' + key)
            if prop['type'] == 'array' and 'enum' in prop['items'] and any((v not in prop['items']['enum'] for v in value)):
                raise ValueError('Unregistered operation')
        rows = self.selected()
        if name == 'inspect_scope':
            findings = self.run / 'benchmark/findings.json'
            if not findings.is_file():
                findings = self.run / 'findings.json'
            ff = json.loads(findings.read_text()) if findings.exists() else []
            codes = defaultdict(int)
            for f in ff:
                codes[f['severity'], f['code']] += 1
            return self.envelope({'available': self.available, 'platform': sorted({r.get('platform', 'Unknown') for r in rows}), 'level': sorted({r.get('level', 'Unknown') for r in rows}), 'input_findings': [{'severity': a, 'code': b, 'count': n} for (a, b), n in codes.items()], 'supported_new_execution': ['fixed R plots', 'analysis report'], 'unsupported_execution': ['fresh RTG benchmark via agent', 'depth/VAF/annotation', 'indels/SVs', 'literature search']})
        if name == 'select_scope':
            candidate = json.loads(json.dumps(self.scope))
            for k, values in args.items():
                if not values:
                    raise ValueError('Selection must be nonempty: ' + k)
                resolved = []
                for v in values:
                    if k=='references':v=self.labels.get(v,v)
                    matches = [a for a in self.available[k] if a == v or (k == 'samples' and a.startswith(v + '_'))]
                    if len(matches) != 1:
                        raise ValueError('Unknown or ambiguous ' + k + ': ' + v + '; inspect_scope for available labels')
                    resolved.append(matches[0])
                candidate[k] = list(dict.fromkeys(resolved)) if k=='references' else sorted(set(resolved))
            if not self.selected(candidate):
                raise ValueError('Selected combination has no saved result rows')
            self.scope = candidate
            return self.envelope({'selection_updated': True})
        if name == 'query_results':
            summary = self.summaries(rows)
            populations = []
            for ct,ref in sorted({(self.cell_type(r),r['reference_id']) for r in rows}):
                pp=[{(r['sample'],r.get('unit')) for r in rows if self.cell_type(r)==ct and r['reference_id']==ref and r['caller']==c and r.get('f1') is not None} for c in self.scope['callers']]
                populations.append({'cell_type':ct,'reference':self.labels.get(ref,ref),'ranking_applicable':len(pp)>=2 and bool(pp[0]) and all(p==pp[0] for p in pp)})
            return self.envelope({'per_sample': [{k: r.get(k) for k in ['sample', 'unit', 'cell_type', 'caller', 'reference_id', 'precision', 'recall', 'f1', 'tp_call', 'tp_truth', 'fp', 'fn', 'eligible_calls', 'eligible_truth']} for r in rows], 'summary': summary, 'ranking_checks': populations, 'aggregation': 'Arithmetic means of defined per-sample values'})
        if name == 'compare_results':
            dimension = args['dimension']
            if dimension in ('callers','cell_types'):
                missing=[{'sample':sample,'cell_type':ct,'caller':c,'reference':ref} for sample in self.scope['samples'] for ct in self.scope['cell_types'] or [None] for c in self.scope['callers'] for ref in self.scope['references'] if not any(r['sample']==sample and self.cell_type(r)==ct and r['caller']==c and self.labels.get(r['reference_id'],r['reference_id'])==ref for r in rows)]
                return self.envelope({'comparison':dimension,'summary':self.summaries(rows),'missing_combinations':missing,'patient_count':len({r['sample'] for r in rows}), 'paired_cell_type_differences':self.type_differences(rows) if dimension=='cell_types' else [],'note':'Means are separate within cell type. Cell types from the same patient are correlated units, not independent patients; no across-type winner or significance claim.'})
            if dimension == 'samples':
                ss = {(r.get('cell_type'), r['reference'], r['caller']): r for r in self.summaries(rows)}
                out = []
                for r in rows:
                    mean = ss[self.cell_type(r), self.labels.get(r['reference_id'], r['reference_id']), r['caller']]['f1']
                    out.append({'sample': r['sample'], 'cell_type':self.cell_type(r), 'caller': r['caller'], 'reference': self.labels.get(r['reference_id'], r['reference_id']), 'f1': r['f1'], 'precision': r['precision'], 'recall': r['recall'], 'fp': r['fp'], 'fn': r['fn'], 'f1_minus_caller_mean': None if mean is None or r['f1'] is None else r['f1'] - mean})
                return self.envelope({'comparison': 'within-caller sample contributions; no significance or causal claim', 'rows': out})
            index = {(r['sample'], r.get('unit'), r['caller'], r['reference_id']): r for r in rows}
            paired = [];ref_pair=self.reference_pair()
            for r in rows:
                if not ref_pair or r['reference_id'] != ref_pair[0]:
                    continue
                other = index.get((r['sample'], r.get('unit'), r['caller'], ref_pair[1]))
                if other:
                    paired.append({'sample': r['sample'], 'cell_type':self.cell_type(r), 'caller': r['caller'], **pair_info(ref_pair,self.labels), 'delta_precision_pp': None if r['precision'] is None or other['precision'] is None else 100 * (other['precision'] - r['precision']), 'delta_recall_pp': None if r['recall'] is None or other['recall'] is None else 100 * (other['recall'] - r['recall']), 'delta_f1_pp': None if r['f1'] is None or other['f1'] is None else 100 * (other['f1'] - r['f1'])})
            return self.envelope({'comparison': 'paired selected reference sets', **pair_info(ref_pair,self.labels), 'paired_rows': paired, 'mean_deltas_pp': [{'cell_type':ct,'caller':c,**{m:sum(v)/len(v) if v else None for m in ['delta_precision_pp','delta_recall_pp','delta_f1_pp'] for v in [[r[m] for r in paired if r['caller']==c and r['cell_type']==ct and r[m] is not None]]}} for ct,c in sorted({(r['cell_type'],r['caller']) for r in paired})], 'paired_samples': len({r['sample'] for r in paired}), 'summary': self.summaries(rows), 'missing_pairs': 'Only complete saved pairs are included; omitted samples must not be assumed zero'})
        if name == 'query_concordance':
            rr = [r for r in self.data.get('concordance', []) if self.type_selected(r,self.scope) and r['sample'] in self.scope['samples'] and r['caller_a'] in self.scope['callers'] and (r['caller_b'] in self.scope['callers'])]
            g = defaultdict(list)
            for r in rr:
                if r.get('jaccard') is not None:
                    g[self.cell_type(r),r['caller_a'], r['caller_b']].append(r)
            return self.envelope({'per_sample': rr, 'summary': [{'cell_type':ct,'caller_a': a, 'caller_b': b, 'mean_jaccard': sum((x['jaccard'] for x in vals)) / len(vals), 'valid_samples': len({x['sample'] for x in vals})} for (ct,a,b), vals in g.items()], 'note': 'Exact saved SNV allele-set agreement; no pooling across patients'})
        if name == 'propose_analysis':
            ops = args['operations']
            if not 1 <= len(ops) <= 4 or len(set(ops)) != len(ops):
                raise ValueError('Choose 1–4 unique operations')
            if len(self.scope['cell_types'])>1 and any(op!='write_report' for op in ops):
                raise ValueError('Select exactly one cell_type for each plotting plan; different cell types are plotted separately')
            pid = uuid.uuid4().hex[:12]
            output = self.run / 'analyses' / pid
            plan = {'plan_id': pid, 'scope': json.loads(json.dumps(self.scope)), 'operations': ops, 'reason': args['reason'], 'input': str(self.source), 'source_sha256': self.source_hash, 'output': str(output), 'approved': False, 'executed': False}
            self.plans[pid] = plan
            return self.envelope({'status': 'await_confirmation', 'plan': plan, 'confirmation': 'Ask the user to enter /confirm ' + pid + '; do not call execute_plan before confirmation'})
        if name == 'execute_plan':
            plan = self.plans.get(args['plan_id'])
            if plan is None:
                raise ValueError('Unknown plan')
            if not plan['approved']:
                raise ValueError('Human confirmation required. No files or new calculations were created.')
            if plan['executed']:
                raise ValueError('Plan already executed; reuse its artifacts')
            if hashlib.sha256(self.source.read_bytes()).hexdigest() != plan['source_sha256']:
                raise ValueError('Source changed; propose a new plan')
            output = Path(plan['output'])
            output.mkdir(parents=True, exist_ok=False)
            plan['executed'] = True
            try:
                artifacts = self.execute(plan, output)
            except Exception as exc:
                raise ValueError('Fixed plan execution failed: ' + type(exc).__name__ + '; inspect ' + str(output)) from None
            return self.envelope({'status': 'complete', 'executed_scope': plan['scope'], 'artifacts': artifacts, 'output': str(output)})
        if name == 'finish':
            if any((e not in self.evidence for e in args['evidence_ids'])):
                raise ValueError('Unknown evidence id')
            if args['kind'] == 'answer' and (not args['evidence_ids']):
                raise ValueError('Answer requires computed evidence')
            self.finished = args
            return self.envelope({'completion': args})
        raise ValueError('Unregistered tool')

    def approve(self, pid):
        if pid not in self.plans:
            raise ValueError('Unknown plan')
        self.plans[pid]['approved'] = True

    def execute(self, plan, out):
        rows = self.selected(plan['scope'])
        deadline = time.monotonic() + 120
        artifacts = []

        def write(name, data):
            path = out / name
            if not data:
                path.write_text('not_applicable\tNo rows\n')
                return path
            with path.open('w') as f:
                w = csv.DictWriter(f, fieldnames=list(dict.fromkeys((k for r in data for k in r))), delimiter='\t')
                w.writeheader()
                w.writerows(data)
            artifacts.append(str(path))
            return path
        write('per_sample.tsv', rows)
        write('summary.tsv', self.summaries(rows))
        index = {(r['sample'], r.get('unit'), r['caller'], r['reference_id']): r for r in rows}
        paired = [];ref_pair=self.reference_pair(plan['scope'])
        for r in rows:
            if not ref_pair or r['reference_id'] != ref_pair[0]:
                continue
            b = index.get((r['sample'], r.get('unit'), r['caller'], ref_pair[1]))
            if b:
                paired.append({'sample': r['sample'], 'cell_type':self.cell_type(r), 'caller': r['caller'], **{m + '_delta_pp': None if r[m] is None or b[m] is None else 100 * (b[m] - r[m]) for m in ['precision', 'recall', 'f1']}})
        if paired:
            write('reference_deltas.tsv', paired)
        for op in plan['operations']:
            if op == 'write_report':
                continue
            rscript = shutil.which(self.rscript)
            if not rscript:
                raise ValueError('Rscript unavailable; supply --rscript')
            data = [{'Sample': r['sample'], 'Tool': r['caller'], 'Precision': r['precision'], 'Sensitivity': r['recall'], 'F_measure': r['f1'], 'Reference': self.labels.get(r['reference_id'], r['reference_id'])} for ref in [x for x in plan['scope']['references']] for r in rows if self.labels.get(r['reference_id'],r['reference_id'])==ref]
            if op == 'plot_reference_sensitivity' and not ref_pair:raise ValueError('Select exactly two reference IDs for paired plotting')
            if op == 'plot_jaccard':
                rr = [r for r in self.data.get('concordance', []) if self.type_selected(r,plan['scope']) and r['sample'] in plan['scope']['samples'] and r['caller_a'] in plan['scope']['callers'] and (r['caller_b'] in plan['scope']['callers'])]
                if not rr:
                    raise ValueError('No comparable pairs')
                data = rr
            table = write(op + '_input.tsv', data)
            code = Path(__file__).parent / 'plotting'
            cmd = [rscript, '--vanilla', str(code / 'analysis_driver.R'), str(code / 'fixed_plots.R'), op, str(table), str(out)]
            with (out / (op + '.log')).open('w') as log:
                subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=max(0.1, deadline-time.monotonic()), check=True)
        figures = list(out.glob('*.png'))
        artifacts.extend((str(p) for p in list(out.glob('*.png')) + list(out.glob('*.pdf'))))
        if 'write_report' in plan['operations']:
            import base64
            report = '<html lang="en"><meta charset="utf-8"><h1>Selected-result analysis</h1><p>Descriptive evidence from saved results. Biallelic SNV record-ALT.</p><pre>' + html.escape(json.dumps(plan['scope'], indent=2)) + '</pre>'
            for p in figures:
                report += '<img style="max-width:650px" src="data:image/png;base64,' + base64.b64encode(p.read_bytes()).decode() + '">'
            from .presentation import table
            summary = self.summaries(rows)
            report += table(summary, list(summary[0])) if summary else '<p>No defined results.</p>'
            report += '</html>'
            (out / 'report.html').write_text(report)
            artifacts.append(str(out / 'report.html'))
        (out / 'plan.json').write_text(json.dumps(plan, indent=2))
        return artifacts
