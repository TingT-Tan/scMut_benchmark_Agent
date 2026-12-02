"""Layout-only invariants: position, scope, balanced strata and unchanged numbers."""
import copy,json,tempfile,unittest,hashlib,base64
from pathlib import Path
from scmut_bench_agent.summary_layout import captions,strip_summary,full_figure_scope,apply


def bundle():
 rows=[];facts=[]
 for ct in ['Epithelial','Myeloid','T']:
  rr=[dict(cell_type=ct,reference='Custom truth',caller='A',precision=.8,recall=.4,f1=.53),dict(cell_type=ct,reference='Custom truth',caller='B',precision=.6,recall=.7,f1=.64)]
  rows.extend(rr)
  facts.extend([{'id':'F'+str(len(facts)+1),'section':'performance','values':{'stratum':ct,'reference':'Custom truth','rows':rr},'evidence_ids':['E1']},{'id':'F'+str(len(facts)+2),'section':'variant_counts','values':{'stratum':ct,'row':{'mean_variant':1234.567,'caller':'A'}},'evidence_ids':['E1']}])
 return {'catalog':{'facts':facts,'scope':{'samples':['Synthetic1'],'callers':['A','B'],'references':['Custom truth'],'cell_types':['Epithelial','Myeloid','T']},'inputs':[{'tool':'query_results','result':{'summary':rows,'evidence_id':'E1'}}],'level':'celltype','source_sha256':'synthetic'},'selection':{'reference_sensitivity':[]},'model':'test-only','generated_at':'test-time'}

class SummaryLayoutTests(unittest.TestCase):
 def test_balanced_cell_type_reference_coverage(self):
  data=captions(bundle())
  for ct in ['Epithelial','Myeloid','T']:
   self.assertIn(('precision_recall',ct,'Custom truth'),data);self.assertIn(('f1',ct,'Custom truth'),data);self.assertIn(('variant_counts',ct,None),data)
 def test_display_format_and_values_not_changed(self):
  b=bundle();before=copy.deepcopy(b);data=captions(b)
  self.assertIn('1,235',data['variant_counts','T',None]['text']);self.assertNotIn('1234.567',data['variant_counts','T',None]['text'])
  self.assertIn('Recall 0.700 with Precision 0.600',data['precision_recall','T','Custom truth']['text']);self.assertIn('Precision 0.800 with Recall 0.400',data['precision_recall','T','Custom truth']['text']);self.assertEqual(b,before)
 def test_legacy_top_block_removed_without_touching_base(self):
  text='<html><h1>Report</h1><section id="assisted-summary"><h2>Main findings</h2><p>old</p></section><h2>Analysis overview</h2><h2>Input checks</h2></html>'
  result=strip_summary(text);self.assertNotIn('Main findings',result);self.assertLess(result.index('Analysis overview'),result.index('Input checks'))
 def test_filtered_summary_cannot_relabel_full_plot(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'benchmark').mkdir();(root/'benchmark/results.json').write_text(json.dumps({'per_sample':[{'sample':s,'caller':'A','cell_type':'T'} for s in ['Synthetic1','Synthetic2']]}))
   self.assertFalse(full_figure_scope(root,bundle(),'T','Custom truth'))
 def test_caption_inserted_after_exact_png_and_evidence_folded(self):
  b=bundle();b['catalog']['scope']['cell_types']=['Epithelial']
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);fig=root/'cell_types/Epithelial/figures';fig.mkdir(parents=True);(root/'benchmark').mkdir();(root/'provenance').mkdir()
   raw=b'Synthetic test PNG identity only';(fig/'variant_counts.png').write_bytes(raw);img='<img src="data:image/png;base64,'+base64.b64encode(raw).decode()+'">'
   text='<html><h2>Analysis overview</h2><h2>Input checks</h2><h2>Results</h2>'+img+'<p>Old finding.</p></html>'
   (root/'report.html').write_text(text);(root/'benchmark/results.json').write_text(json.dumps({'per_sample':[{'sample':'Synthetic1','caller':'A','cell_type':'Epithelial'}]}))
   record=apply(root,b,'<details id="summary-provenance"><summary>Evidence</summary><!-- PANEL_EVIDENCE --></details>');result=(root/'report.html').read_text()
   self.assertIn(img+'<p class="report-explanation"',result);self.assertNotIn('Old finding',result);self.assertIn('1,235',result);self.assertEqual((fig/'variant_counts.png').read_bytes(),raw);self.assertEqual(record['panels'][0]['cell_type'],'Epithelial')

if __name__=='__main__':unittest.main()
