"""Evidence/confirmation/failure-path checks; no model, R or RTG required."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from scmut_bench_agent.unified_agent import UnifiedTools
from scmut_bench_agent.summary import SECTIONS,validate,render_selection
from scmut_bench_agent.saved_report import export

class DeliveryTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.run=self.root/'run'
  for name in ('benchmark','tables','figures','provenance'):(self.run/name).mkdir(parents=True)
  rows=[]
  for sample in ['Synthetic1','Synthetic2']:
   for caller in ['GATK','Monovar']:
    for ref in ['WES_hap_PASS3','WES_GATK_FreeBayes_shared']:
     rows.append(dict(sample=sample,unit='pool',caller=caller,reference_id=ref,mode='reference',platform='10x',level='pool',evaluation_mode='record-alt',precision=.5,recall=.75,f1=.6,tp_call=3,tp_truth=3,fp=3,fn=1,eligible_calls=6,eligible_truth=4))
  data={'per_sample':rows,'concordance':[dict(sample=s,unit='pool',platform='10x',level='pool',caller_a='GATK',caller_b='Monovar',jaccard=.25) for s in ['Synthetic1','Synthetic2']]}
  (self.run/'benchmark/results.json').write_text(json.dumps(data));(self.run/'benchmark/config.json').write_text(json.dumps({'calls':rows,'truths':[]}));(self.run/'pipeline_config.json').write_text('{}')
  (self.run/'report.html').write_text('<html><h1>Base</h1><h2>Results</h2></html>')
  (self.run/'tables/variant_counts.tsv').write_text('Sample\ttool\tn\nSynthetic1\tGATK\t6\nSynthetic2\tGATK\t6\n')
  self.tools=UnifiedTools(self.run,self.root/'session')
 def choice(self):
  catalog=self.tools.call('summary_facts',{})['catalog'];return catalog,{s:[f['id'] for f in catalog['facts'] if f['section']==s][:1] for s in SECTIONS}
 def test_free_text_numbers_and_wrong_fact_ids_rejected(self):
  cat,chosen=self.choice();validate(chosen,cat)
  for wrong in ({**chosen,'performance':['Precision is 0.999']},{**chosen,'performance':['F999']},{**chosen,'extra':['F1']}):
   with self.assertRaises(ValueError):validate(wrong,cat)
 def test_new_scope_invalidates_summary_choice(self):
  self.choice();self.tools.call('select_scope',{'samples':['Synthetic1']})
  with self.assertRaises(ValueError):self.tools.call('submit_summary',{s:[] for s in SECTIONS})
 def test_confirmation_guard_and_unknown_tool(self):
  p=self.tools.call('propose_analysis',{'operations':['plot_f1'],'reason':'Test'})['plan']
  with self.assertRaises(ValueError):self.tools.call('execute_plan',{'plan_id':p['plan_id']})
  self.assertFalse(Path(p['output']).exists())
  with self.assertRaises(ValueError):self.tools.call('shell',{'command':'anything'})
 def test_plan_scope_frozen_and_live_scope_restored(self):
  self.tools.call('select_scope',{'samples':['Synthetic1']});p=self.tools.call('propose_analysis',{'operations':['plot_f1'],'reason':'Test'})['plan']
  self.tools.call('select_scope',{'samples':['Synthetic2']});self.tools.approve(p['plan_id'])
  seen=[]
  def execute(plan,out):seen.extend(r['sample'] for r in self.tools.backend.selected());return []
  with patch.object(self.tools.backend,'execute',execute):self.tools.call('execute_plan',{'plan_id':p['plan_id']})
  self.assertEqual(set(seen),{'Synthetic1'});self.assertEqual(self.tools.scope['samples'],['Synthetic2'])
  with self.assertRaises(ValueError):self.tools.call('execute_plan',{'plan_id':p['plan_id']})
 def test_model_failure_preserves_base_and_marks_missing_summary(self):
  out=self.root/'failed_optional'
  with patch('scmut_bench_agent.summary.generate',side_effect=RuntimeError('Unavailable')):result=export(self.run,out,llm_summary=True)
  self.assertEqual(result['summary'],'not_generated');self.assertIn('not generated',(out/'report.html').read_text());self.assertEqual((self.run/'report.html').read_text(),'<html><h1>Base</h1><h2>Results</h2></html>')
 def test_summary_output_source_hash_checked(self):
  _,chosen=self.choice();self.tools.call('submit_summary',chosen);bundle=self.tools.summary_selection
  (self.run/'benchmark/results.json').write_text('{}')
  with self.assertRaises(ValueError):render_selection(bundle,self.run)
 def test_summary_input_table_hash_checked(self):
  _,chosen=self.choice();self.tools.call('submit_summary',chosen);bundle=self.tools.summary_selection
  (self.run/'tables/variant_counts.tsv').write_text('Sample\ttool\tn\nSynthetic1\tGATK\t999999\n')
  with self.assertRaises(ValueError):render_selection(bundle,self.run)
 def test_plain_export_does_not_need_model_and_protects_output(self):
  result=export(self.run,self.root/'plain');self.assertEqual(result['summary'],'disabled')
  with self.assertRaises(ValueError):export(self.run,self.root/'plain')

if __name__=='__main__':unittest.main()
