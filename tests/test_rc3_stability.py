import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from scmut_bench_agent.scientific_facts import metric_ranks, guard_rank_claims
from scmut_bench_agent.workspace_tools.broker import validate

class ScientificFacts(unittest.TestCase):
    def evidence(self):
        rows=[{'caller':'Monopogen','recall':.739},{'caller':'Freebayes','recall':.734},{'caller':'Strelka2','recall':.757}]
        ranks=metric_ranks(rows,'recall',lambda c,m:{'P4','P5','P6'})
        return [{'computed_comparisons':[{'reference':'GATK-only','metric_ranks':{'recall':ranks}}]}]
    def test_recall_middle_not_lowest(self):
        ev=self.evidence();rows=ev[0]['computed_comparisons'][0]['metric_ranks']['recall']['rows']
        self.assertEqual(next(r['rank'] for r in rows if r['caller']=='Monopogen'),2)
        with self.assertRaisesRegex(ValueError,'Contradictory'):
            guard_rank_claims('Monopogen has the lowest recall of the three in both sets.',ev)
        guard_rank_claims('Strelka2 has the highest recall under GATK-only.',ev)
    def test_decimal_and_local_patient_do_not_become_cohort_extremes(self):
        guard_rank_claims('P5 has lowest F1: Freebayes 0.655 under GATK-only.',self.evidence())
        guard_rank_claims('Strelka2 has the highest recall (0.757) under GATK-only.',self.evidence())
    def test_direction_reversed_rejected(self):
        with self.assertRaisesRegex(ValueError,'direction'):
            guard_rank_claims('Change is GATK-only minus GATK+FreeBayes.',self.evidence())
    def test_mechanistic_explanation_rejected(self):
        with self.assertRaisesRegex(ValueError,'causal'):
            guard_rank_claims('Mechanistically it is caused by better biology.',self.evidence())
    def test_delta_sign_rejected(self):
        ev=[{'reference_delta_facts':[{'caller':'Monopogen','delta_f1_pp':3.0}]}]
        with self.assertRaisesRegex(ValueError,'Contradictory reference delta'):
            guard_rank_claims('Monopogen delta F1 is -3.0 percentage points',ev)
        guard_rank_claims('Monopogen delta F1 is +3.0 percentage points',ev)
    def test_unequal_coverage_no_rank(self):
        rank=metric_ranks([{'caller':'A','f1':.8},{'caller':'B','f1':.7}], 'f1',lambda c,m:{'P4'} if c=='A' else {'P4','P5'})
        self.assertFalse(rank['applicable']);self.assertEqual(rank['rows'],[])
    def test_enum_error_lists_values(self):
        with self.assertRaisesRegex(ValueError,'allowed values: samples, callers'):
            validate({'properties':{'dimension':{'type':'string','enum':['samples','callers']}},'required':['dimension']},{'dimension':'patient'})

class InterpretationFailures(unittest.TestCase):
    def run_failure(self,kind):
        from scmut_bench_agent.interpretation import generate
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);(out/'provenance').mkdir();(out/'report.html').write_text('usable base')
            proc=MagicMock();proc.pid=999999
            if kind=='timeout':
                import subprocess
                proc.wait.side_effect=[subprocess.TimeoutExpired('worker',.001),0]
            else:proc.wait.return_value=1
            with patch('scmut_bench_agent.interpretation.scientific_hashes',return_value={}),patch('scmut_bench_agent.interpretation.subprocess.Popen',return_value=proc) as popen,patch('scmut_bench_agent.interpretation.os.killpg'),patch('scmut_bench_agent.report_view.rerender'),patch('scmut_bench_agent.report_view.archives'):
                result=generate(out,timeout=.001)
                self.assertEqual(result['status'],'unavailable');self.assertIn('error',result)
                self.assertEqual(popen.call_args.args[0][1:3],['-I','-m'])
                self.assertEqual((out/'report.html').read_text(),'usable base')
    def test_timeout_preserves_base(self):self.run_failure('timeout')
    def test_worker_crash_preserves_base(self):self.run_failure('crash')
    def test_invalid_rank_and_unknown_panel_not_accepted(self):
        from scmut_bench_agent.interpretation import validate as check
        cat={'panels':{'performance|Pool|GATK-only':['E1']}}
        with self.assertRaises(ValueError):check({'performance|Pool|GATK-only':[['Monopogen is lowest']]},cat)


class AgentCorrection(unittest.TestCase):
    def test_wrong_recall_finish_rejected_then_corrected(self):
        from test_api_agent import Tools, Scripted, call, DEFS
        from scmut_bench_agent.api_agent import APIAgent
        ev=ScientificFacts().evidence()[0]
        class EvidenceTools(Tools):
            def call(self,name,args):
                if name=='query':return {'evidence_id':'E1',**ev}
                return super().call(name,args)
        bad={'kind':'answer','message':'Monopogen has the lowest recall of the three in both sets.','evidence_ids':['E1']}
        good={**bad,'message':'Monopogen has Recall rank 2 under GATK-only.'}
        with tempfile.TemporaryDirectory() as d:
            c=APIAgent(EvidenceTools(),DEFS,'Use facts',d,Scripted([call('query',{}),call('finish',bad,2),call('finish',good,3)]))
            self.assertEqual(c.ask('Check recall')['answer'],good['message'])
            self.assertFalse(c.calls[1]['success']);self.assertIn('Contradictory',c.calls[1]['result']['error'])
    def test_wrong_delta_finish_rejected_then_corrected(self):
        from test_api_agent import Tools, Scripted, call, DEFS
        from scmut_bench_agent.api_agent import APIAgent
        class EvidenceTools(Tools):
            def call(self,name,args):
                if name=='query':return {'evidence_id':'E1','reference_delta_facts':[{'caller':'Monopogen','delta_f1_pp':2.4}]}
                return super().call(name,args)
        bad={'kind':'answer','message':'Monopogen delta F1 is -2.4 percentage points','evidence_ids':['E1']}
        good={**bad,'message':'Monopogen delta F1 is +2.4 percentage points'}
        with tempfile.TemporaryDirectory() as d:
            c=APIAgent(EvidenceTools(),DEFS,'Use facts',d,Scripted([call('query',{}),call('finish',bad,2),call('finish',good,3)]))
            self.assertEqual(c.ask('Check delta')['answer'],good['message']);self.assertFalse(c.calls[1]['success'])

class JobWarnings(unittest.TestCase):
    def test_computation_success_with_failed_optional_AI_is_explicit(self):
        from scmut_bench_agent.workspace_tools.broker import WorkspaceTools
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);job=root/'jobs/job1';tools=WorkspaceTools.__new__(WorkspaceTools)
            tools.work=root;tools.session=root;tools.checks={'check1':{'records':[],'kind':'benchmark'}}
            tools.settings={'job_timeout':20,'llm_summary':True,'_progress':lambda text:None}
            tools.rscript='unused';tools.model='scripted-not-real';tools.job={'job_id':'job1','status':'running'}
            plan={'check_id':'check1','output':str(job),'plan_id':'job1','kind':'benchmark','summary':{'RTG_tasks':0}}
            proc=MagicMock();proc.poll.return_value=0;proc.returncode=0
            backend=MagicMock();backend.scope={}
            def build(raw,scope,out,rscript):
                (out/'benchmark').mkdir(parents=True);(out/'benchmark/results.json').write_text(json.dumps({'per_sample':[{'mode':'reference'}]}))
            with patch('scmut_bench_agent.workspace_tools.runtime.verify'),patch('scmut_bench_agent.workspace_tools.broker.container_command',return_value=['true']),patch('scmut_bench_agent.workspace_tools.broker.subprocess.Popen',return_value=proc),patch('scmut_bench_agent.workspace_tools.broker.UnifiedTools',return_value=backend),patch('scmut_bench_agent.selected_report.build',side_effect=build),patch('scmut_bench_agent.interpretation.generate',return_value={'status':'unavailable','error':'API unavailable'}):
                tools.worker(plan)
            self.assertEqual(tools.job['status'],'complete');self.assertEqual(tools.job['overall'],'completed_with_warnings')
            self.assertEqual(tools.job['phases'],{'benchmark':'complete','fixed_r':'complete','html':'complete','interpretation':'failed','packaging':'complete'})
            self.assertEqual(tools.job['interpretation_error'],'API unavailable')

if __name__=='__main__':unittest.main()
