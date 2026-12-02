"""One level-aware session, existing model transport, immutable approved plans."""
import base64,copy,hashlib,json,shutil,subprocess,time,uuid
from datetime import datetime,timezone
from pathlib import Path
from .analysis_agent import AnalysisClient,INSTRUCTIONS as GENERAL_INSTRUCTIONS
from .analysis_tools import AnalysisTools,TOOLS as GENERAL_TOOLS,spec
from .smartseq_agent import SmartTools,TOOLS as SMART_TOOLS,INSTRUCTIONS as SMART_INSTRUCTIONS
from .chat_client import Client
from .saved_report import level
from .presentation import table,write_tsv
from .summary import SECTIONS,build,validate

SUMMARY_TOOLS=[spec('summary_facts','Query actual result/compare/concordance tools and read saved counts. Return code-rendered evidence facts; no HTML/image reading.'),spec('submit_summary','Select zero to two fact IDs per report module. Required scope and limitations. No free prose, numbers or HTML. Store structured selection in session; no report files created.',{k:{'type':'array','items':{'type':'string'}} for k in SECTIONS},list(SECTIONS))]
PLAN_TOOLS=[copy.deepcopy(t) for t in GENERAL_TOOLS if t['name'] in ('propose_analysis','execute_plan')]
PLAN_TOOLS[0]['inputSchema']['properties']['include_summary']={'type':'boolean'}
EXTRA='''All three result levels use this session entry. For new output use propose_analysis, then wait for trusted /confirm; execute_plan cannot self-approve. Smart plots reuse patient-level fixed functions and confirmed patient-equal rules. Before exporting a report, summary_facts can gather evidence and submit_summary can select zero to two registered facts for each module (scope and limitations required). These are structured facts, not free text. Choose available modules and relevant reference changes/stability. Model-selected IDs are validated; never invent an ID or supply a numeric string. submit_summary only stores the choice in memory. include_summary=true in an output plan freezes that validated selection; it requires an existing submit_summary. Existing base report figures retain the full primary scope; selected analysis and summary explicitly label their own scope. No arbitrary shell, generated code, RTG or config generation. Numeric arithmetic in prose must use tool-provided differences, not model guesses. Config-only run remains independent of any model.'''

class UnifiedTools:
    def __init__(self,run,session,rscript='Rscript'):
        self.rscript=rscript;self.kind=level(run);self.backend=(SmartTools if self.kind=='smartseq' else AnalysisTools)(run,session,rscript)
        self.catalog=None;self.summary_selection=None;self.model=None
        base=SMART_TOOLS if self.kind=='smartseq' else GENERAL_TOOLS
        self.schemas=[t for t in base if t['name'] not in ('propose_analysis','execute_plan')]+PLAN_TOOLS+SUMMARY_TOOLS
    def __getattr__(self,k):return getattr(self.backend,k)
    @property
    def finished(self):return self.backend.finished
    @finished.setter
    def finished(self,v):self.backend.finished=v
    def approve(self,pid):
        plan=self.plans.get(pid)
        if not plan or plan['executed']:raise ValueError('Unknown or executed plan')
        plan['approved']=True
    def call(self,name,args):
        if name not in ('summary_facts','submit_summary','propose_analysis','execute_plan'):
            result=self.backend.call(name,args)
            if name=='inspect_scope':
                result['analysis_level']=self.kind
                result['registered_tools']=[t['name'] for t in self.schemas]
                result['execution']='Saved-result queries directly; fixed R figures and new report exports require a confirmed plan. Fresh RTG remains config-only.'
            return result
        schema=next(t['inputSchema'] for t in self.schemas if t['name']==name)
        if not isinstance(args,dict) or set(args)-set(schema['properties']) or set(schema['required'])-set(args):raise ValueError('Invalid registered arguments')
        if name=='summary_facts':
            self.catalog=build(self.backend,self.kind)
            return self.backend.envelope({'catalog':self.catalog})
        if name=='submit_summary':
            if self.catalog is None or self.catalog['scope']!=self.scope:raise ValueError('Call summary_facts for the current scope first')
            validate(args,self.catalog)
            self.summary_selection={'selection':copy.deepcopy(args),'catalog':copy.deepcopy(self.catalog),'model':self.model,'generated_at':datetime.now(timezone.utc).isoformat()}
            return self.backend.envelope({'structured_summary':'validated','selected_fact_ids':args,'output_created':False})
        if name=='propose_analysis':
            ops=args['operations'];valid=PLAN_TOOLS[0]['inputSchema']['properties']['operations']['items']['enum']
            if not isinstance(ops,list) or not 1<=len(ops)<=4 or len(set(ops))!=len(ops) or any(x not in valid for x in ops):raise ValueError('Choose 1–4 distinct registered operations')
            if not isinstance(args['reason'],str) or type(args.get('include_summary',False)) is not bool:raise ValueError('Invalid plan reason/summary flag')
            if self.kind=='celltype' and len(self.scope['cell_types'])!=1 and any(x!='write_report' for x in ops):raise ValueError('Select one cell type per plotting plan')
            if args.get('include_summary') and (not self.summary_selection or self.summary_selection['catalog']['scope']!=self.scope):raise ValueError('Select a validated summary for the current scope first')
            pid=uuid.uuid4().hex[:12];plan={'plan_id':pid,'scope':copy.deepcopy(self.scope),'operations':ops,'reason':args['reason'],'input':str(self.source),'source_sha256':self.source_hash,'output':str(self.run/'analyses'/pid),'approved':False,'executed':False,'summary':copy.deepcopy(self.summary_selection) if args.get('include_summary') else None}
            self.plans[pid]=plan
            return self.backend.envelope({'status':'await_confirmation','plan':plan})
        plan=self.plans.get(args['plan_id'])
        if not plan or not plan['approved']:raise ValueError('Human confirmation required; no outputs created')
        if plan['executed']:raise ValueError('Already executed; reuse saved outputs')
        if hashlib.sha256(self.source.read_bytes()).hexdigest()!=plan['source_sha256']:raise ValueError('Result source changed')
        out=Path(plan['output']);out.mkdir(parents=True,exist_ok=False);plan['executed']=True
        # The plan's frozen scope controls execution, even after chat selection changes.
        scope=copy.deepcopy(self.scope);self.backend.scope=copy.deepcopy(plan['scope'])
        try:
            if self.kind=='smartseq':artifacts=self.execute_smart(plan,out)
            else:artifacts=self.backend.execute(plan,out)
            if 'write_report' in plan['operations']:
                from .saved_report import export,attach,archives,scope_table
                delivered=out/'report_export';export(self.run,delivered,selection=plan['summary'])
                fragment='<section><h2>Selected-result analysis</h2><p>The following supplementary scope applies to this analysis only.</p>'+scope_table(plan['scope'])
                for p in sorted(out.rglob('*.png')):
                    if 'report_export' not in p.parts:fragment+='<img style="max-width:650px;width:100%" src="data:image/png;base64,'+base64.b64encode(p.read_bytes()).decode()+'">'
                fragment+='<p><a href="../plan.json">Selected analysis plan</a></p></section>'
                # No links leaving the portable report: copy the approved plan locally.
                fragment=fragment.replace('../plan.json','provenance/selected_plan.json')
                (delivered/'provenance/selected_plan.json').write_text(json.dumps(plan,indent=2))
                attach(delivered,fragment);archives(delivered);artifacts.append(str(delivered/'report.html'))
            (out/'plan.json').write_text(json.dumps(plan,indent=2))
            return self.backend.envelope({'status':'complete','executed_scope':plan['scope'],'artifacts':artifacts,'output':str(out)})
        except Exception as exc:
            (out/'failure.txt').write_text(type(exc).__name__+': '+str(exc));raise ValueError('Approved plan failed; see '+str(out/'failure.txt')) from None
        finally:self.backend.scope=scope
    def execute_smart(self,plan,out):
        d=self.backend.calculations();(out/'tables').mkdir();(out/'figures').mkdir()
        for name,key in [('cell_performance','per_cell'),('patient_performance','per_patient'),('summaries','summaries'),('jaccard_mean','concordance_summary'),('reference_sensitivity','reference_sensitivity')]:write_tsv(out/'tables'/(name+'.tsv'),d[key])
        present={r['reference_id'] for r in self.backend.selected()};refs=[r for r in ['WES_hap_PASS3','WES_GATK_FreeBayes_shared'] if r in present]+sorted(present-{'WES_hap_PASS3','WES_GATK_FreeBayes_shared'});write_tsv(out/'tables/plot_reference_labels.tsv',[{'reference_id':r,'label':self.labels.get(r,r)} for r in refs])
        code=Path(__file__).parent/'plotting';deadline=time.monotonic()+300
        for op in plan['operations']:
            if op=='write_report':continue
            with (out/(op+'.log')).open('w') as log:subprocess.run([self.rscript,'--vanilla',str(code/'selected_smart_driver.R'),str(code/'fixed_plots.R'),op,str(out)],stdout=log,stderr=subprocess.STDOUT,timeout=max(1,deadline-time.monotonic()),check=True)
        return [str(p) for p in out.rglob('*') if p.is_file()]

class UnifiedClient(AnalysisClient):
    def __init__(self,run,session,rscript='Rscript'):
        self.analysis=UnifiedTools(run,session,rscript);self.turn_count=0;self.repeats={};self.turn_deadline=float('inf')
        Client.__init__(self,session,Path(run)/'tables/performance.tsv',labels={v:k for k,v in self.analysis.labels.items()},run_id=Path(run).name)
        self.analysis.model=self.model
    def rpc(self,method,params):
        if method=='thread/start':params={**params,'dynamicTools':self.analysis.schemas,'baseInstructions':(SMART_INSTRUCTIONS.replace('Patient/cell plots and fresh evaluation are config-driven, not exposed tools in this first Smart slice.','Fresh evaluation remains config-driven; approved fixed plotting tools are now available.') if self.analysis.kind=='smartseq' else GENERAL_INSTRUCTIONS)+EXTRA}
        return Client.rpc(self,method,params)

    def receive(self,deadline):
        message=Client.receive(self,deadline)
        params=message.get('params',{})
        error=params.get('error') or params.get('turn',{}).get('error')
        if error:
            # Only model-turn errors; never account/authentication responses.
            entry={'method':message.get('method'),'error':error}
            with (self.logdir/'model_errors.jsonl').open('a') as stream:stream.write(json.dumps(entry)+'\n')
        return message

    def save(self):
        AnalysisClient.save(self)
        if self.analysis.summary_selection is not None:
            (self.logdir/'summary_state.json').write_text(json.dumps(self.analysis.summary_selection,ensure_ascii=False,indent=2))
