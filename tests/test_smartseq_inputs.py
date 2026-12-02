import tempfile,json,csv,unittest
from pathlib import Path
from scmut_bench_agent.smartseq_inputs import load
from scmut_bench_agent.inputs import InputError
class SmartInputTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  (self.root/'x.bed').write_text('chr1\t0\t10\n')
  for name,alias in [('call.vcf','SRR1'),('truth.vcf','SRR2')]:
   (self.root/name).write_text('##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t'+alias+'\n')
  self.cells=[dict(sample='BC01',cell='SRR1',wes_id='SRR2',bed='x.bed')]
  self.calls=[dict(sample='BC01',cell='SRR1',unit='SRR1',wes_id='SRR2',caller='GATK',platform='Smart-seq2',level='cell',vcf='call.vcf',vcf_sample='SRR1',bed='x.bed')]
  self.truth=[dict(sample='BC01',wes_id='SRR2',reference_id='WES_hap_PASS3',vcf='truth.vcf',vcf_sample='SRR2')]
  self.policy=dict(cells_manifest='cells.tsv',callers=['GATK'],minimum_truth=10,truth_basis='reference',jaccard_weighting='patient_equal',workers=1,missing_policy='stop',max_cells=200)
 def write(self):
  for name,rows in [('cells.tsv',self.cells),('calls.tsv',self.calls),('truths.tsv',self.truth)]:
   with (self.root/name).open('w') as f:
    w=csv.DictWriter(f,delimiter='\t',fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
  (self.root/'eval.json').write_text(json.dumps(dict(manifest='calls.tsv',truth_manifest='truths.tsv',backend='snv-demo')))
  (self.root/'config.json').write_text(json.dumps(dict(evaluation='eval.json',output='output',smartseq=self.policy)))
 def test_explicit_binding_and_header(self):
  self.write();_,_,cells,missing=load(self.root/'config.json');self.assertEqual(len(cells),1);self.assertEqual(missing,[])
  self.calls[0]['vcf_sample']='SRR9';self.write()
  with self.assertRaisesRegex(InputError,'Ambiguous'):load(self.root/'config.json')
 def test_header_conflict_even_if_alias_declared(self):
  self.calls[0]['vcf_sample']='SRR9';(self.root/'call.vcf').write_text('##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSRR9\n');self.write()
  with self.assertRaisesRegex(InputError,'conflicts'):load(self.root/'config.json')
 def test_wrong_wes_and_duplicate_cells_stop(self):
  self.truth[0]['wes_id']='SRR7';self.write()
  with self.assertRaisesRegex(InputError,'WES mismatch'):load(self.root/'config.json')
  self.truth[0]['wes_id']='SRR2';self.cells.append(dict(self.cells[0]));self.write()
  with self.assertRaisesRegex(InputError,'Duplicate'):load(self.root/'config.json')
 def test_missing_caller_is_not_empty_callset(self):
  (self.root/'call.vcf').unlink();self.write()
  with self.assertRaisesRegex(InputError,'Missing caller'):load(self.root/'config.json')
  self.policy['missing_policy']='record_missing';self.write();_,_,_,missing=load(self.root/'config.json');self.assertEqual(len(missing),1)
 def test_unconfirmed_rules_block(self):
  self.policy['truth_basis']=None;self.write()
  with self.assertRaisesRegex(InputError,'pending'):load(self.root/'config.json')
if __name__=='__main__':unittest.main()
