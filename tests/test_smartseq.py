"""Patient weighting and cell-specific edge conditions; no real data required."""
import unittest
from scmut_bench_agent.engine import metrics
from scmut_bench_agent.smartseq_stats import performance,concordance,variant_counts,reference_comparison
P={'minimum_truth':0,'truth_basis':'reference','jaccard_weighting':'patient_equal'}
def row(p,c,tp,fp,fn,ref='WES_hap_PASS3',tb=None):
 return dict(sample=p,unit=c,cell=c,caller='GATK',reference_id=ref,**metrics(tp,fp,fn,tb))
class SmartSummaries(unittest.TestCase):
 def test_patients_equal_not_cells_equal(self):
  rows=[row('A','a1',1,1,0),row('A','a2',0,2,1),row('B','b1',1,0,0)]
  d=performance(rows,P)
  self.assertAlmostEqual(d['summaries'][0]['f1'],2/3)
  self.assertNotAlmostEqual(d['summaries'][0]['f1'],sum(r['f1'] for r in rows)/3)
  self.assertEqual(d['summaries'][0]['f1_defined_patients'],2)
 def test_empty_call_missing_and_zero_are_distinct(self):
  d=performance([row('A','a1',0,0,2),row('A','a2',0,2,2)],P)
  r=d['per_patient'][0];self.assertEqual(r['recall'],0);self.assertEqual(r['f1_defined_cells'],1);self.assertEqual(r['f1'],0)
  self.assertEqual(r['precision_defined_cells'],1)
  empty=performance([row('A','a1',0,0,2)],P)['per_patient'][0]
  self.assertIsNone(empty['precision']);self.assertIsNone(empty['f1'])
 def test_threshold_and_distinct_tp_bases(self):
  rows=[row('A','a1',2,0,8,tb=1)]
  ref=performance(rows,{**P,'minimum_truth':10})
  old=performance(rows,{**P,'minimum_truth':10,'truth_basis':'legacy_call_tp'})
  self.assertFalse(ref['per_cell'][0]['included']);self.assertTrue(old['per_cell'][0]['included'])
  self.assertIsNone(ref['summaries'][0]['f1'])
 def test_missing_caller_prevents_best(self):
  d=performance([row('A','a1',1,1,0)],{**P,'callers':['GATK','Monovar']})
  self.assertFalse(d['ranking_checks'][0]['ranking_applicable'])
 def test_counts_patient_sd(self):
  pp,ss=variant_counts([dict(sample='A',caller='GATK',n=0),dict(sample='A',caller='GATK',n=10),dict(sample='B',caller='GATK',n=15)])
  self.assertEqual(ss[0]['mean_variant'],10);self.assertEqual(pp[0]['n_cells'],2)
 def test_jaccard_weight_and_self_na(self):
  rows=[dict(sample=p,cell=c,caller_a='GATK',caller_b='Monovar',jaccard=v) for p,c,v in [('A','a1',0.),('A','a2',0.),('B','b1',1.)]]
  _,patient=concordance(rows,'patient_equal');_,cell=concordance(rows,'cell_equal')
  self.assertEqual(patient[0]['jaccard'],.5);self.assertAlmostEqual(cell[0]['jaccard'],1/3)
  _,ss=concordance([dict(sample='A',caller_a='GATK',caller_b='GATK',jaccard=None)],'patient_equal')
  self.assertIsNone(ss[0]['jaccard']);self.assertEqual(ss[0]['defined_cells'],0)
 def test_reference_pairs_require_both_thresholds(self):
  rows=[row('A','a1',5,1,5),row('A','a1',4,1,5,ref='WES_GATK_FreeBayes_shared')]
  cells,patients=reference_comparison(rows,{**P,'minimum_truth':10});self.assertEqual(cells,[])
  cells,patients=reference_comparison(rows,P)
  self.assertEqual(len(cells),1)
  self.assertAlmostEqual(patients[0]['delta_f1_pp'],100*(rows[1]['f1']-rows[0]['f1']))

class SmartPairOrientation(unittest.TestCase):
 def test_manifest_order_does_not_split_pair(self):
  rows=[dict(sample='A',cell='a1',caller_a='GATK',caller_b='Monovar',jaccard=0.),dict(sample='A',cell='a2',caller_a='Monovar',caller_b='GATK',jaccard=1.)]
  patients,summary=concordance(rows,'patient_equal')
  self.assertEqual(len(summary),1);self.assertEqual(summary[0]['jaccard'],.5);self.assertEqual(patients[0]['defined_cells'],2)

class SmartScopeTests(unittest.TestCase):
 def setUp(self):
  import tempfile,json
  from pathlib import Path
  from scmut_bench_agent.smartseq_stats import describe
  from scmut_bench_agent.smartseq_agent import SmartTools
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name);(self.path/'benchmark').mkdir()
  self.rows=[row('A','a1',1,1,0),row('A','a2',0,0,2),row('B','b1',1,0,0)]
  policy={**P,'callers':['GATK']}
  cells=[{'sample':r['sample'],'cell':r['unit']} for r in self.rows]
  data={'per_sample':self.rows,'selected_cells':cells,'counts':[dict(sample=r['sample'],cell=r['unit'],caller=r['caller'],n=r['tp_call']+r['fp']) for r in self.rows],'concordance':[],'policy':policy,'missing_inputs':[]}
  (self.path/'benchmark/results.json').write_text(json.dumps(data));(self.path/'pipeline_config.json').write_text('{}')
  self.a=SmartTools(self.path,self.path,'Rscript')
 def test_scope_persistence_and_explicit_reset(self):
  self.a.call('select_scope',{'patients':['A']});self.a.call('select_scope',{'cells':['a1']})
  self.a.call('select_scope',{'references':['GATK-only']})
  q=self.a.call('query_results',{});self.assertEqual(q['cell_count'],1);self.assertEqual(q['patient_count'],1)
  with self.assertRaises(ValueError):self.a.call('select_scope',{'patients':['B']})
  self.assertEqual(self.a.scope['patients'],['A'])
  self.a.call('select_scope',{'patients':['B'],'cells':None});self.assertEqual(self.a.call('query_results',{})['effective_cells'],['b1'])
 def test_patient_aggregate_and_empty_cell(self):
  self.a.call('select_scope',{'cells':['a2']});q=self.a.call('query_results',{})
  self.assertIsNone(q['summaries'][0]['f1']);self.assertEqual(q['summaries'][0]['f1_defined_patients'],0)
 def test_unknown_and_arbitrary_execution_rejected(self):
  for tool,args in [('select_scope',{'patients':['MISSING']}),('shell',{'command':'ls'}),('execute_plan',{'plan_id':'anything'})]:
   with self.assertRaises(ValueError):self.a.call(tool,args)
 def test_large_details_are_bounded_without_changing_means(self):
  import json
  from scmut_bench_agent.smartseq_agent import SmartTools
  data=json.loads((self.path/'benchmark/results.json').read_text());base=self.rows[0]
  data['per_sample']=[{**base,'unit':'a'+str(i),'cell':'a'+str(i)} for i in range(100)]
  data['selected_cells']=[{'sample':'A','cell':r['unit']} for r in data['per_sample']]
  data['counts']=[{'sample':'A','cell':r['unit'],'caller':'GATK','n':2} for r in data['per_sample']]
  (self.path/'benchmark/results.json').write_text(json.dumps(data));a=SmartTools(self.path,self.path,'Rscript')
  summary=a.call('query_results',{});detail=a.call('query_results',{'detail':'cells','offset':3,'limit':7})
  self.assertEqual(summary['per_cell'],[]);self.assertEqual(summary['cell_rows_total'],100)
  self.assertEqual(len(detail['per_cell']),7);self.assertEqual(detail['per_cell'][0]['unit'],'a3')
  self.assertEqual(summary['summaries'],detail['summaries']);self.assertEqual(summary['summaries'][0]['evaluated_cells'],100)
 def test_patient_differences_computed_in_tool(self):
  q=self.a.call('compare_results',{'dimension':'patients'})
  self.assertEqual(len(q['differences']),1)
  d=q['differences'][0];self.assertEqual(d['direction'],'A minus B')
  self.assertAlmostEqual(d['delta_f1_pp'],100*((2/3)-1))
 def test_missing_evaluation_cannot_hide_as_undefined_metric(self):
  rows=[row('A','a1',1,0,0),{**row('A','a1',1,0,0),'caller':'Monovar'},{**row('A','a2',0,0,1),'caller':'Monovar'}]
  p={**P,'callers':['GATK','Monovar']}
  self.assertFalse(performance(rows,p)['ranking_checks'][0]['ranking_applicable'])

if __name__=='__main__':unittest.main()
