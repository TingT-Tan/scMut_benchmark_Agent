import unittest,tempfile,json,os,threading
from pathlib import Path
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from scmut_bench_agent.api_agent import APIAgent,APITransport
from scmut_bench_agent.analysis_tools import spec
class Tools:
 def __init__(self):self.finished=None;self.scope={'samples':['A']};self.approved=set();self.executions=0
 def approve(self,p):self.approved.add(p)
 def call(self,name,args):
  if name=='query':return {'evidence_id':'E1','precision':.75}
  if name=='execute':
   if args['id'] not in self.approved:raise ValueError('Human confirmation required')
   self.executions+=1;return {'evidence_id':'E2'}
  if name=='finish':
   if args['kind']=='answer' and not args['evidence_ids']:raise ValueError('Evidence required')
   self.finished=args;return {'complete':True}
DEFS=[spec('query','query'),spec('execute','execute',{'id':{'type':'string'}},['id']),spec('finish','finish',{'kind':{'type':'string'},'message':{'type':'string'},'evidence_ids':{'type':'array','items':{'type':'string'}}},['kind','message','evidence_ids'])]
def call(name,args,i=1):return {'role':'assistant','content':None,'tool_calls':[{'id':str(i),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}]}
class Scripted:
 model='protocol-test-only';key='unit-secret-never-log'
 def __init__(self,replies):self.replies=iter(replies)
 def complete(self,*args,**kw):return next(self.replies)
class APITests(unittest.TestCase):
 def test_actual_results_returned_and_context_retained(self):
  replies=[call('query',{}),call('finish',{'kind':'answer','message':'Precision 0.750','evidence_ids':['E1']},2)]*2
  with tempfile.TemporaryDirectory() as d:
   a=APIAgent(Tools(),DEFS,'system',d,Scripted(replies));self.assertEqual(a.ask('first')['answer'],'Precision 0.750');a.ask('followup');self.assertEqual(sum(m['role']=='user' for m in a.messages),2);self.assertIn('0.75',json.dumps(a.messages));self.assertNotIn(a.transport.key,Path(d,'api_session.json').read_text())
 def test_model_cannot_self_approve(self):
  with tempfile.TemporaryDirectory() as d:
   t=Tools();a=APIAgent(t,DEFS,'system',d,Scripted([call('execute',{'id':'p'}),call('finish',{'kind':'informational','message':'needs approval','evidence_ids':[]},2)]));a.ask('execute');self.assertEqual(t.executions,0);self.assertFalse(a.calls[0]['success'])
 def test_unregistered_and_budget(self):
  with tempfile.TemporaryDirectory() as d:
   a=APIAgent(Tools(),DEFS,'system',d,Scripted([call('shell',{'cmd':'bad'})]),max_steps=1)
   with self.assertRaises(RuntimeError):a.ask('go')
   self.assertFalse(a.calls[0]['success'])
 def test_text_only_answer_withheld(self):
  with tempfile.TemporaryDirectory() as d:
   a=APIAgent(Tools(),DEFS,'system',d,Scripted([{'content':'invented number'}]))
   with self.assertRaises(RuntimeError):a.ask('question')
 def test_missing_credentials_and_url_boundary(self):
  with patch.dict(os.environ,{},clear=True):
   with self.assertRaises(ValueError):APITransport()
  with patch.dict(os.environ,{'SCMUT_API_KEY':'x'}):
   with self.assertRaises(ValueError):APITransport('http://external.example/v1','model')
 def test_http_protocol_not_real_model(self):
  seen=[]
  class H(BaseHTTPRequestHandler):
   def log_message(self,*a):pass
   def do_POST(self):
    data=json.loads(self.rfile.read(int(self.headers['Content-Length'])));seen.append({'path':self.path,'payload':data,'auth_ok':self.headers['Authorization']=='Bearer unit-secret-never-log'});b=json.dumps({'choices':[{'message':call('query',{})}]}).encode();self.send_response(200);self.end_headers();self.wfile.write(b)
  s=ThreadingHTTPServer(('127.0.0.1',0),H);threading.Thread(target=s.serve_forever,daemon=True).start()
  try:
   with patch.dict(os.environ,{'SCMUT_API_KEY':'unit-secret-never-log'}):
    APITransport('http://127.0.0.1:'+str(s.server_port)+'/v1','protocol-test').complete([{'role':'user','content':'q'}],DEFS)
   self.assertEqual(seen[0]['path'],'/v1/chat/completions');self.assertTrue(seen[0]['auth_ok']);self.assertEqual(seen[0]['payload']['tools'][0]['function']['name'],'query')
  finally:s.shutdown();s.server_close()
 def test_private_env_is_not_executed(self):
  from scmut_bench_agent.api_agent import load_api_env
  with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{},clear=True):
   p=Path(d)/'api.env';p.write_text('export DEEPSEEK_API_KEY="private-test-key"\nSCMUT_API_BASE_URL=https://api.deepseek.com\nSCMUT_API_MODEL=deepseek-flash\nIGNORED=$(do-not-execute)\n');load_api_env(p);t=APITransport();self.assertEqual(t.key,'private-test-key');self.assertNotIn('IGNORED',os.environ)
 def test_bounded_finish_reminder_and_private_reasoning(self):
  replies=[call('query',{}),{'role':'assistant','content':'unvalidated prose','reasoning_content':'private-reasoning-not-logged'},call('finish',{'kind':'answer','message':'Precision 0.750','evidence_ids':['E1']},3)]
  with tempfile.TemporaryDirectory() as d:
   a=APIAgent(Tools(),DEFS,'system',d,Scripted(replies));self.assertEqual(a.ask('query')['answer'],'Precision 0.750');self.assertTrue(any('reasoning_content' in m for m in a.messages));self.assertNotIn('private-reasoning-not-logged',Path(d,'api_session.json').read_text())
 def test_second_text_finish_is_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   a=APIAgent(Tools(),DEFS,'system',d,Scripted([call('query',{}),{'role':'assistant','content':'text'},{'role':'assistant','content':'text again'}]))
   with self.assertRaises(RuntimeError):a.ask('query')
 def test_nonretryable_check_blocks_parameter_variants(self):
  class Failing(Tools):
   checks=0
   def call(self,name,args):
    if name=='check_inputs':self.checks+=1;return {'status':'validation_failed','retryable':False,'errors':[{'code':'fatal','message':'concrete reason'}]}
    return super().call(name,args)
  defs=DEFS+[spec('check_inputs','check',{'config_path':{'type':'string'}},['config_path'])]
  with tempfile.TemporaryDirectory() as d:
   t=Failing();a=APIAgent(t,defs,'system',d,Scripted([call('check_inputs',{'config_path':'a'}),call('check_inputs',{'config_path':'b'},2),call('finish',{'kind':'informational','message':'blocked','evidence_ids':[]},3)]));a.ask('check');self.assertEqual(t.checks,1);self.assertFalse(a.calls[0]['success']);self.assertFalse(a.calls[1]['success'])
