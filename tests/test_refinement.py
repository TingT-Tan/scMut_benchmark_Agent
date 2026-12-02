import unittest
from scmut_bench_agent.chat_client import Client

class QueryBoundaries(unittest.TestCase):
    def client(self):
        c=Client.__new__(Client)
        c.rows=[dict(sample=s,caller=t,reference_id='r',precision='0.8',recall='0.8',f1=v,platform='smartseq',level='pool') for s,t,v in [('A','X','0.9'),('A','Y','0.8'),('B','Y','0.8')]]
        c.labels={'Reference':'r'};c.scope={'samples':['A','B'],'reference':'Reference'};c.run_id='test'
        return c
    def test_unequal_population_suppresses_best(self):
        c=self.client();self.assertEqual(c.tool('query_metrics',{})['highest_f1'],[])
    def test_common_population_allows_best(self):
        c=self.client();r=c.tool('query_metrics',{'samples':['A']});self.assertEqual(r['highest_f1'][0]['caller'],'X')
    def test_metadata_from_table(self):
        c=self.client();self.assertEqual(c.tool('view_scope',{})['platform'],['smartseq'])
    def test_unknown_selection_atomic(self):
        c=self.client();before=dict(c.scope)
        with self.assertRaises(ValueError):c.tool('filter_results',{'samples':['A'],'reference':'missing'})
        self.assertEqual(c.scope,before)
    def test_nonfinite_not_ranked(self):
        c=self.client();c.rows[0]['f1']='nan';self.assertEqual(c.tool('query_metrics',{})['highest_f1'],[])
