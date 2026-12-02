"""Regression for all-undefined result serialization; scientific values stay null."""
import json,tempfile,unittest
from pathlib import Path
from scmut_bench_agent.engine import Engine

class EmptyRegionSerialization(unittest.TestCase):
    def test_undefined_summary_is_saved_as_null(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=Engine({},Path(directory))
            engine.results['summaries']=[dict(caller='Monopogen',platform='10x',level='pool',reference_id='truth',units=2,precision_macro=None,recall_macro=None,f1_macro=None,rank_f1=None)]
            engine.save_results()
            result=json.loads((Path(directory)/'results.json').read_text())
            self.assertIsNone(result['summaries'][0]['f1_macro'])
            self.assertIn('precision=NA',result['interpretations'][0]['text'])

if __name__=='__main__':unittest.main()
