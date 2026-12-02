import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
from scmut_bench_agent.interpretation import worker
class InterpretationRepair(unittest.TestCase):
 def test_wrong_panel_rejected_then_corrected(self):
  cat={'panels':{'panelA':['E1'],'panelB':['E2']},'source_sha256':'sha','scope':{},'level':'pool'}
  class Transport:
   model='scripted-not-a-real-model'
   def __init__(self,*a,**k):self.requests=[];self.n=0
   def complete(self,messages,definitions):
    self.n+=1;self.requests.append({'success':True})
    if self.n==1:name,args='get_report_evidence',{}
    elif self.n==2:name,args='submit_interpretation',{'panelA':[['E2']],'panelB':[['E1']]}
    else:
     self.assert_error=messages[-1]['content'];assert 'wrong-panel' in self.assert_error;name,args='submit_interpretation',{'panelA':[['E1']],'panelB':[['E2']]}
    return {'role':'assistant','content':None,'tool_calls':[{'id':str(self.n),'function':{'name':name,'arguments':json.dumps(args)}}]}
  with tempfile.TemporaryDirectory() as d,patch('scmut_bench_agent.interpretation.catalog',return_value=cat),patch('scmut_bench_agent.api_agent.APITransport',Transport):
   worker(Path(d),Path(d),'model',None);calls=json.loads(Path(d,'tool_calls.json').read_text());self.assertFalse(calls[1]['result']['validated']);self.assertTrue(calls[2]['result']['validated']);self.assertEqual(len(json.loads(Path(d,'api_requests.json').read_text())),3)
