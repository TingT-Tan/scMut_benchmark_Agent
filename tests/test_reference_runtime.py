import unittest,tempfile,json,os
from pathlib import Path
from scmut_bench_agent.workspace_tools.safety import SafeFS
from scmut_bench_agent.workspace_tools.runtime import reference_record,verify,cleanup_failed
class ReferenceTests(unittest.TestCase):
 def test_cached_hash_no_copy_and_mutation_blocks(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);work=r/'work';work.mkdir();f=work/'genome.fa';f.write_text('AAAA');settings={'output_root':str(r/'out')};fs=SafeFS([work]);a=reference_record(fs,f,settings);b=reference_record(fs,f,settings);self.assertEqual(a,b);self.assertEqual(a['snapshot'],str(f));self.assertEqual(len(list((r/'out/reference_hashes').glob('*.json'))),1);verify([a],work);f.write_text('TTTT')
   with self.assertRaises(ValueError):verify([a],work)
 def test_symlink_reference_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);(r/'real').write_text('data');(r/'link').symlink_to(r/'real')
   with self.assertRaises(ValueError):reference_record(SafeFS([r]),r/'link',{'output_root':str(r/'cache')})
 def test_cleanup_only_owned_stage_preserves_diagnostics(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);stage=r/'staging/abc';(stage/'host').mkdir(parents=True);(stage/'host/config.json').write_text('{}');(stage/'large').write_bytes(b'x'*100);settings={'_active_snapshot':str(stage)}
   dest=cleanup_failed(r,settings,ValueError('exact cause'));self.assertFalse(stage.exists());self.assertTrue(Path(dest,'host/config.json').exists());self.assertEqual(json.loads(Path(dest,'failure.json').read_text())['error'],'exact cause')
   settings['_active_snapshot']=str(r/'outside')
   with self.assertRaises(ValueError):cleanup_failed(r,settings,ValueError())

 def test_fasta_is_file_sdf_membership_is_directory(self):
  from scmut_bench_agent.workspace_tools.inputs import Snapshot
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);work=r/'work';work.mkdir();(work/'genome.fa').write_text('ACGT');(work/'genome.fa.fai').write_text('index');sdf=work/'genome.sdf';sdf.mkdir();(sdf/'mainIndex').write_text('index');session=r/'session';session.mkdir();snap=Snapshot(SafeFS([work]),work,session,100);snap.settings={'output_root':str(r/'out')};snap.reference(work/'genome.fa','fasta');snap.reference(sdf,'sdf');self.assertNotIn('reference_root',snap.records[0]);verify(snap.records,work);(sdf/'added').write_text('new')
   with self.assertRaises(ValueError):verify(snap.records,work)
