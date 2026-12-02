"""Presentation-only tests; no scientific evaluators, plotting or model access."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from scmut_bench_agent.terminal_ui import TerminalUI, TraceStream, Console


@unittest.skipIf(Console is None, 'Rich not installed; plain fallback has separate coverage')
class TerminalPresentation(unittest.TestCase):
    def make(self, width=80, **kwargs):
        stream=io.StringIO(); ui=TerminalUI(stream=stream, **kwargs);ui.console.width=width
        return ui,stream

    def test_markdown_and_raw_history(self):
        markdown='## Precision 与 Recall\n\n**Bold** and *italic*\n\n| Caller | F1 |\n|---|---|\n| Monopogen | 0.845 |\n\n- 中文要点\n\n```text\nscmut --help\n```'
        with tempfile.TemporaryDirectory() as d:
            ui,s=self.make(log=Path(d)/'trace.jsonl');ui.answer(markdown)
            text=s.getvalue();self.assertNotIn('**Bold**',text);self.assertNotIn('## Precision',text)
            for value in ['0.845','Monopogen','中文要点','scmut --help']:self.assertIn(value,text)
            self.assertEqual(json.loads((Path(d)/'trace.jsonl').read_text())['text'],markdown)

    def test_narrow_unicode_table(self):
        from wcwidth import wcswidth
        ui,s=self.make(width=40)
        ui.answer('## 中文结果\n\n| Caller | Precision | Recall | F1 |\n|---|---|---|---|\n| Monopogen | 0.926 | 0.739 | 0.821 |')
        self.assertIn('0.821',s.getvalue());self.assertTrue(all(wcswidth(x)<=40 for x in s.getvalue().splitlines()))

    def test_no_color_and_redirect(self):
        with patch.dict(os.environ,{'NO_COLOR':'1'}):
            ui,s=self.make();ui.answer('## Heading\n**bold**');ui.notice('Success','success')
        self.assertNotIn('\x1b',s.getvalue());self.assertIn('Heading',s.getvalue())

    def test_connection_is_verified_only_after_success(self):
        ui,s=self.make();ui.startup('test','model','Saved results','demo','session')
        ui.connection([]);ui.connection([{'success':False}]);self.assertFalse(ui.connected)
        ui.connection([{'success':True}]);ui.connection([{'success':True}]);self.assertEqual(s.getvalue().count('API connected'),1)

    def test_plan_types_and_missing_summary(self):
        for plan in [
            {'plan_id':'a','summary':{'patients':['P4','P5'],'callers':['A','B'],'references':['GATK-only'],'RTG_tasks':4,'level':'pool'},'output':'new'},
            {'plan_id':'b','scope':{'samples':['P4'],'callers':['A'],'references':['GATK-only']},'operations':['write_report'],'output':'new'},
            {'plan_id':'c','operations':['retry_interpretation'],'output':'new'},
            {'plan_id':'d','summary':'unexpected legacy shape','output':'new'}]:
            ui,s=self.make(width=60);ui.plan(plan,'pool','10x');self.assertIn('/confirm '+plan['plan_id'],s.getvalue())

    def test_summary_evidence_bundle_does_not_hide_plan_scope(self):
        ui,s=self.make();ui.plan({'plan_id':'scope','summary':{'catalog':{'facts':[]}},'scope':{'samples':['P5','P6'],'callers':['A','B'],'references':['Truth']},'output':'new'})
        self.assertIn('P5, P6',s.getvalue());self.assertIn('Truth',s.getvalue())

    def test_retry_scope_policy_separate_from_chat_selection(self):
        ui,s=self.make();ui.plan({'plan_id':'retry','scope':{'samples':['P5']},'operations':['retry_interpretation'],'report_scope':'entire existing report; no refiltering','output':'new'})
        self.assertIn('Scope policy',s.getvalue());self.assertIn('Chat patients',s.getvalue())

    def test_tools_deduplicated_failures_visible(self):
        ui,s=self.make();calls=[{'tool':'query_results','success':True,'result':{}},{'tool':'compare_results','success':False,'result':{'error':'Invalid enum: dimension'}},{'tool':'finish','success':True,'result':{}}]
        ui.tools(calls);ui.tools(calls);text=s.getvalue();self.assertEqual(text.count('Querying benchmark results'),1);self.assertIn('Invalid enum: dimension',text);self.assertNotIn('finish',text)

    def test_raw_trace_preserved_default_not_duplicated(self):
        with tempfile.TemporaryDirectory() as d:
            ui,s=self.make(log=Path(d)/'trace.jsonl');c=SimpleNamespace(calls=[],transport=SimpleNamespace(requests=[]));sink=TraceStream(ui,c)
            sink.write('[tool] query_results started\n[tool] query_results finished in 0.02 s\n');c.calls.append({'tool':'query_results','success':True,'result':{}})
            sink.write('[model] Request; elapsed 1.0 s\n');ui.tools(c.calls)
            self.assertEqual(s.getvalue().count('Querying benchmark results'),1);self.assertNotIn('[model]',s.getvalue());self.assertIn('0.02 s',s.getvalue());self.assertIn('started',(Path(d)/'trace.jsonl').read_text())

    def test_verbose_details_and_unknown_errors_are_visible(self):
        ui,s=self.make(verbose=True)
        ui.tools([{'tool':'compare_results','arguments':{'dimension':'samples'},'result':{'rows':[{'f1':0.821}]},'success':True}])
        self.assertIn('dimension',s.getvalue());self.assertIn('0.821',s.getvalue())
        c=SimpleNamespace(calls=[],transport=SimpleNamespace(requests=[]));sink=TraceStream(ui,c)
        sink.write('ERROR: important diagnostic\n');self.assertIn('important diagnostic',s.getvalue())
    def test_queued_fallback_does_not_overwrite_input(self):
        ui,s=self.make();self.assertIsNone(ui.prompt_session)
        def read(prompt):
            ui.notice('background completion','success');self.assertNotIn('background',s.getvalue());return '完整输入 text'
        with patch('builtins.input',read):self.assertEqual(ui.read(),'完整输入 text')
        self.assertEqual(s.getvalue().count('background completion'),1)

    def test_warning_completion_not_green_success(self):
        ui,s=self.make();ui.job({'status':'complete','overall':'completed_with_warnings','elapsed_seconds':2.5,'phases':{'benchmark':'complete','interpretation':'failed'},'interpretation_error':'API timed out'})
        self.assertIn('Completed with warnings',s.getvalue());self.assertIn('API timed out',s.getvalue());self.assertEqual(ui.phase,'Completed with warnings')

    def test_failed_execution_does_not_offer_AI_only_repair(self):
        ui,s=self.make();ui.job({'status':'failed','phases':{'benchmark':'failed'},'error':'Missing input'})
        self.assertIn('Failed',s.getvalue());self.assertNotIn('Scientific outputs are retained',s.getvalue());self.assertNotIn('interpretation-only retry',s.getvalue())

    def test_real_counter_only(self):
        ui,s=self.make();ui.stage('RTG completed 14/18');text=''.join(x[1] for x in ui.toolbar());self.assertIn('14/18',text)
        ui.stage('Generating AI interpretations');self.assertIsNone(ui.rtg);self.assertNotIn('%',''.join(x[1] for x in ui.toolbar()))

    def test_secret_not_in_presentation_logs(self):
        with tempfile.TemporaryDirectory() as d:
            ui,s=self.make(key='not-a-real-private-key',log=Path(d)/'trace.jsonl');ui.answer('**not-a-real-private-key**')
            self.assertNotIn('not-a-real-private-key',s.getvalue());self.assertNotIn('not-a-real-private-key',(Path(d)/'trace.jsonl').read_text())


class PlainFallback(unittest.TestCase):
    def test_without_rich(self):
        with patch('scmut_bench_agent.terminal_ui.Console',None):
            s=io.StringIO();u=TerminalUI(stream=s);u.answer('**原始 Markdown**');u.stage('Input validation')
            self.assertIn('**原始 Markdown**',s.getvalue());self.assertNotIn('\x1b',s.getvalue())

if __name__=='__main__':unittest.main()
