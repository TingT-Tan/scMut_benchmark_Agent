"""Minimal saved-result tools: no model, RTG, or original data required."""
import json,tempfile,unittest
from pathlib import Path
from scmut_bench_agent.analysis_tools import AnalysisTools
class AnalysisTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.run=Path(self.tmp.name)
  rows=[]
  for s in ['A','B']:
   for c in ['Monopogen','GATK']:
    for ref in ['WES_hap_PASS3','WES_GATK_FreeBayes_shared']:
     rows.append(dict(sample=s,unit=s,caller=c,reference_id=ref,mode='reference',platform='10x',level='pool',evaluation_mode='record_alt',precision=.5,recall=.75,f1=.6,tp_call=3,tp_truth=3,fp=3,fn=1,eligible_calls=6,eligible_truth=4))
  self.data={'per_sample':rows,'concordance':[]};(self.run/'results.json').write_text(json.dumps(self.data))
  self.a=AnalysisTools(self.run,self.run/'session','Rscript')
 def test_numeric_scope_and_delta(self):
  self.a.call('select_scope',{'samples':['A'],'callers':['GATK']})
  r=self.a.call('query_results',{});self.assertEqual(len(r['per_sample']),2);self.assertEqual(r['summary'][0]['f1'],.6)
  self.assertFalse(r['ranking_checks'][0]['ranking_applicable'])
  self.assertEqual(self.a.call('compare_results',{'dimension':'references'})['paired_rows'][0]['delta_f1_pp'],0)
 def test_invalid_atomic_and_schema(self):
  before=json.loads(json.dumps(self.a.scope))
  for n,args in [('select_scope',{'samples':['A'],'callers':['bad']}),('select_scope',{'samples':[]}),('query_results',{'shell':'ls'}),('propose_analysis',{'operations':['shell'],'reason':'x'})]:
   with self.assertRaises(ValueError):self.a.call(n,args)
   self.assertEqual(self.a.scope,before)
 def test_confirm_and_replay(self):
  p=self.a.call('propose_analysis',{'operations':['write_report'],'reason':'test'})['plan'];out=Path(p['output'])
  with self.assertRaises(ValueError):self.a.call('execute_plan',{'plan_id':p['plan_id']})
  self.assertFalse(out.exists());self.a.approve(p['plan_id']);r=self.a.call('execute_plan',{'plan_id':p['plan_id']})
  self.assertTrue((out/'report.html').is_file())
  with self.assertRaises(ValueError):self.a.call('execute_plan',{'plan_id':p['plan_id']})
 def test_unequal_coverage(self):
  self.a.rows=[r for r in self.a.rows if not(r['sample']=='B' and r['caller']=='GATK')]
  self.assertTrue(all(not r['ranking_applicable'] for r in self.a.call('query_results',{})['ranking_checks']))
 def test_source_changed_blocks_execution(self):
  p=self.a.call('propose_analysis',{'operations':['write_report'],'reason':'test'})['plan'];self.a.approve(p['plan_id'])
  (self.run/'results.json').write_text('{}')
  with self.assertRaises(ValueError):self.a.call('execute_plan',{'plan_id':p['plan_id']})
 def test_loop_budgets(self):
  from scmut_bench_agent.analysis_agent import AnalysisClient
  c=AnalysisClient.__new__(AnalysisClient);c.analysis=self.a;c.turn_count=0;c.repeats={};c.turn_deadline=float('inf')
  c.tool('inspect_scope',{});c.tool('inspect_scope',{})
  with self.assertRaisesRegex(ValueError,'Repeated'):c.tool('inspect_scope',{})
  c.turn_count=16;c.repeats={}
  with self.assertRaisesRegex(ValueError,'budget'):c.tool('inspect_scope',{})
  c.turn_count=0;c.turn_deadline=0
  with self.assertRaisesRegex(ValueError,'budget'):c.tool('inspect_scope',{})
 def test_approved_scope_is_frozen(self):
  self.a.call('select_scope',{'samples':['A']})
  p=self.a.call('propose_analysis',{'operations':['write_report'],'reason':'test'})['plan']
  self.a.call('select_scope',{'samples':['B']});self.a.approve(p['plan_id'])
  self.a.call('execute_plan',{'plan_id':p['plan_id']})
  import csv
  rows=list(csv.DictReader((Path(p['output'])/'per_sample.tsv').open(),delimiter='\t'))
  self.assertEqual({r['sample'] for r in rows},{'A'})
 def test_nonanalytical_finish_needs_no_evidence(self):
  for kind in ['informational','clarify']:
   r=self.a.call('finish',{'kind':kind,'message':'Hello or clarification','evidence_ids':[]})
   self.assertEqual(r['completion']['kind'],kind)
  with self.assertRaisesRegex(ValueError,'evidence'):
   self.a.call('finish',{'kind':'answer','message':'F1 is low','evidence_ids':[]})
 def test_default_log_has_no_message_or_arguments(self):
  from scmut_bench_agent.analysis_agent import tool_status
  for ok in [True,False]:
   text=tool_status({'tool':'finish','success':ok,'arguments':{'message':'DUPLICATED ANSWER'},'result':{'error':'verbose'}})
   self.assertEqual(text,'Tool: finish '+('OK' if ok else 'FAILED'))
   self.assertNotIn('DUPLICATED',text)
if __name__=='__main__':unittest.main()
