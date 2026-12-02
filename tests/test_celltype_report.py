"""Presentation semantics only; no VCF, RTG or plotting execution."""
import csv,json,tempfile,unittest
from pathlib import Path
from scmut_bench_agent.celltype_report import saved_checks,regions_description,display_table
class SavedReportTests(unittest.TestCase):
 def fixture(self,root,different_bed=False):
  for ct in ['Epithelial','T']:
   child=root/'cell_types'/ct;(child/'benchmark').mkdir(parents=True);(child/'tables').mkdir()
   bed='T.bed' if ct=='T' and different_bed else 'shared.bed'
   cfg={'calls':[],'truths':[{'sample':'P4','reference_id':'truth','vcf':'shared.vcf','bed':bed}], 'fasta':'reference.fa','sdf':'reference.sdf','filter':'PASS_or_dot','evaluation_mode':'record-alt'}
   (child/'benchmark/config.json').write_text(json.dumps(cfg))
   info={'kind':'truth','index':0,'bed':bed,'path':'shared.vcf','selected_sample':'P4','reference_bases_checked':True,'counts':{},'group':['P4','10x','celltype',ct]}
   (child/'benchmark/inventory.json').write_text(json.dumps([info]))
   check={'Sample':'P4','Caller or reference':'truth','Declared assembly':'Unknown','Contig naming':'Compatible naming','Normalization status':'Unconfirmed; not normalized here','SNV records':'3','Indel records':'0','Multiallelic records':'0','Unsupported records':'0','Status':'Review assembly / sample aliases'}
   with (child/'tables/input_checks.tsv').open('w') as f:
    w=csv.DictWriter(f,delimiter='\t',fieldnames=list(check));w.writeheader();w.writerow(check)
 def test_unknown_is_separate_from_naming_compatibility(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root);rows,mapping=saved_checks(root,['Epithelial','T'],{})
   self.assertEqual(len(rows),1);self.assertEqual(rows[0]['Cell type'],'Epithelial, T')
   self.assertTrue(rows[0]['_unknown']);self.assertTrue(rows[0]['_confirmed_naming']);self.assertFalse(rows[0]['_review'])
   self.assertNotIn('incompatible',rows[0]['Status'].lower());self.assertEqual(len(mapping),2)
 def test_different_check_conditions_are_not_merged(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root,True);rows,_=saved_checks(root,['Epithelial','T'],{})
   self.assertEqual(len(rows),2)
 def test_regions_follow_metadata_not_filename_depth(self):
  cfg={'calls':[{'sample':'P4','bed':'unverified_WES30.bed'}],'truths':[{'sample':'P4','bed':'unverified_WES30.bed'}]}
  text=regions_description(cfg);self.assertIn('configured BED',text);self.assertNotIn('callable',text);self.assertNotIn('30',text)
 def test_display_precision_does_not_change_values(self):
  rows=[{'metric':.482987654321,'delta':.123456789}];out=display_table(rows,[('metric','F1'),('delta','ΔF1 (pp)')],pp=('delta',))
  self.assertIn('0.483',out);self.assertIn('0.1',out);self.assertEqual(rows[0]['delta'],.123456789)
if __name__=='__main__':unittest.main()
