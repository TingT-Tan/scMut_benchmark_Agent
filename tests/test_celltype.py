"""Cell-type identity, stratification and patient denominator regressions."""
import json,tempfile,unittest
from pathlib import Path
from scmut_bench_agent.celltype import validate
from scmut_bench_agent.analysis_tools import AnalysisTools
from scmut_bench_agent.inputs import InputError
class CellTypeTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  rows=[]
  for s in ['P4_cSCC','P5_cSCC']:
   for ct in ['Epithelial','T']:
    for c in ['Monovar','SComatic']:
     for ref in ['WES_hap_PASS3','WES_GATK_FreeBayes_shared']:
      rows.append(dict(sample=s,unit=ct,cell_type=ct,caller=c,reference_id=ref,mode='reference',platform='10x',level='celltype',evaluation_mode='record-alt',precision=.8,recall=.8,f1=.8 if ct=='T' else .2,tp_call=4,tp_truth=4,fp=1,fn=1,eligible_calls=5,eligible_truth=5))
  pairs=[dict(sample=s,unit=ct,cell_type=ct,platform='10x',level='celltype',caller_a='Monovar',caller_b='SComatic',jaccard=.9 if ct=='T' else .1) for s in ['P4_cSCC','P5_cSCC'] for ct in ['T','Epithelial']]
  (self.root/'results.json').write_text(json.dumps({'per_sample':rows,'concordance':pairs}))
  self.a=AnalysisTools(self.root,self.root,'Rscript')
 def test_separate_means_and_patient_n(self):
  r=self.a.call('query_results',{})
  self.assertEqual(r['valid_samples'],2)
  self.assertEqual({x['f1'] for x in r['summary']},{.2,.8})
  self.assertTrue(all(x['N']==2 and x['f1_defined_n']==2 for x in r['summary']))
  c=self.a.call('compare_results',{'dimension':'cell_types'})
  self.assertEqual(c['patient_count'],2)
  self.assertTrue(all(abs(r['delta_f1_pp']+60)<1e-10 for r in c['paired_cell_type_differences']))
 def test_followup_scope_and_unit_differences(self):
  self.a.call('select_scope',{'cell_types':['T'],'samples':['P4']})
  self.a.call('select_scope',{'references':['GATK-only']})
  q=self.a.call('query_results',{})
  self.assertEqual({r['unit'] for r in q['per_sample']},{'T'});self.assertEqual(q['valid_samples'],1)
  self.assertEqual({r['f1'] for r in self.a.call('compare_results',{'dimension':'samples'})['rows']},{.8})
  self.assertEqual(self.a.scope['cell_types'],['T'])
 def test_concordance_strata_and_invalid_filter(self):
  q=self.a.call('query_concordance',{})
  self.assertEqual({r['mean_jaccard'] for r in q['summary']},{.1,.9})
  before=json.loads(json.dumps(self.a.scope))
  with self.assertRaises(ValueError):self.a.call('select_scope',{'cell_types':['Missing']})
  self.assertEqual(before,self.a.scope)
 def test_no_mixed_plot_plan(self):
  with self.assertRaisesRegex(ValueError,'one cell_type'):self.a.call('propose_analysis',{'operations':['plot_f1'],'reason':'test'})
 def test_pairing_validation(self):
  cfg={'calls':[dict(sample='P4',unit='T',cell_type='T',caller='Monovar',platform='10x',level='celltype',bed='b')],'truths':[dict(sample='P4',reference_id='truth',bed='b')],'backend':'snv-demo'}
  validate(cfg)
  cfg['calls'][0]['unit']='P4_T'
  with self.assertRaises(InputError):validate(cfg)
  cfg['calls'][0]['unit']='T';cfg['truths'][0]['bed']='other'
  with self.assertRaisesRegex(InputError,'Conflicting'):validate(cfg)
 def test_missing_patient_truth(self):
  cfg={'calls':[dict(sample=s,unit='T',cell_type='T',caller='Monovar',platform='10x',level='celltype',bed='b') for s in ['P4','P5']],'truths':[dict(sample='P4',reference_id='truth',bed='b')],'backend':'snv-demo'}
  with self.assertRaisesRegex(InputError,'Missing patient'):validate(cfg)
 def test_no_legacy_cell_type_guessing(self):
  data=json.loads((self.root/'results.json').read_text())
  del data['per_sample'][0]['cell_type']
  (self.root/'results.json').write_text(json.dumps(data))
  with self.assertRaisesRegex(ValueError,'Explicit cell_type metadata'):AnalysisTools(self.root,self.root,'Rscript')
if __name__=='__main__':unittest.main()
