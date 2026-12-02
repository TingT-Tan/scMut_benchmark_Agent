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
RETRY_TOOL=spec('propose_interpretation_retry','Plan an interpretation-only copy of the active report. No RTG, R plots, statistics or large staging; trusted confirmation required. The full report scope is retained.',{'reason':{'type':'string'}},['reason'])
PLAN_TOOLS=[copy.deepcopy(t) for t in GENERAL_TOOLS if t['name'] in ('propose_analysis','execute_plan')]
PLAN_TOOLS[0]['inputSchema']['properties']['include_summary']={'type':'boolean'}
EXTRA='''All three result levels use this session entry. New outputs require propose_analysis and trusted human confirmation; execute_plan cannot self-approve. Report export rebuilds tables and fixed R figures from the frozen selection. When enabled, one additional model turn organizes validated selected-result facts into section interpretations. No prior summary_facts/submit_summary is required to propose a report. include_summary=false disables report interpretation. Existing summary tools remain available for evidence queries. No arbitrary shell, generated code, RTG or config generation. Never substitute full-scope figures for selected results. Numeric claims and differences require actual tool evidence. Config-only ordinary runs remain independent of model access.'''

class UnifiedTools:
    def __init__(self,run,session,rscript='Rscript'):
        self.session=Path(session);self.session.mkdir(parents=True,exist_ok=True)
        self.rscript=rscript;self.kind=level(run);self.backend=(SmartTools if self.kind=='smartseq' else AnalysisTools)(run,session,rscript)
        self.catalog=None;self.summary_selection=None;self.model=None;self.interpretation_options=None
        base=SMART_TOOLS if self.kind=='smartseq' else GENERAL_TOOLS
        self.schemas=[t for t in base if t['name'] not in ('propose_analysis','execute_plan')]+PLAN_TOOLS+SUMMARY_TOOLS+[RETRY_TOOL]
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
        if name not in ('summary_facts','submit_summary','propose_analysis','execute_plan','propose_interpretation_retry'):
            result=self.backend.call(name,args)
            if name=='inspect_scope':
                result['analysis_level']=self.kind
                result['registered_tools']=[t['name'] for t in self.schemas]
                result['execution']='Saved-result queries directly; fixed R figures and new report exports require a confirmed plan. For fresh RTG use the workspace agent with original input mappings; saved-result tools do not evaluate VCFs.'
            return result
        schema=next(t['inputSchema'] for t in self.schemas if t['name']==name)
        if not isinstance(args,dict) or set(args)-set(schema['properties']) or set(schema['required'])-set(args):raise ValueError('Invalid registered arguments')
        if name=='propose_interpretation_retry':
            if not (self.run/'scope_manifest.json').is_file():
                raise ValueError('An existing evidence report with scope_manifest.json is required')
            pid=uuid.uuid4().hex[:12]
            plan={'plan_id':pid,'scope':copy.deepcopy(self.scope),'operations':['retry_interpretation'],
                  'reason':args['reason'],'source_sha256':self.source_hash,
                  'output':str(self.session/'analyses'/pid),'approved':False,'executed':False,
                  'rtg_tasks':0,'r_plotting_tasks':0,'report_scope':'entire existing report; no refiltering'}
            from .interpretation import scientific_hashes
            plan['scientific_sha256']=scientific_hashes(self.run)
            self.plans[pid]=plan
            return self.backend.envelope({'status':'await_confirmation','plan':plan})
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
            if 'write_report' not in ops and args.get('include_summary') and (not self.summary_selection or self.summary_selection['catalog']['scope']!=self.scope):raise ValueError('Select a validated summary for the current scope first')
            pid=uuid.uuid4().hex[:12];plan={'plan_id':pid,'scope':copy.deepcopy(self.scope),'operations':ops,'reason':args['reason'],'input':str(self.source),'source_sha256':self.source_hash,'output':str((self.run.parent/'selected_analyses'/self.run.name if self.run==self.session or self.run in self.session.parents else self.session)/'analyses'/pid),'approved':False,'executed':False,'summary':copy.deepcopy(self.summary_selection) if args.get('include_summary') else None,'include_interpretation':args.get('include_summary',True)}
            if 'write_report' in ops:
                from .selected_report import source_hashes
                plan['input_sha256']=source_hashes(self.run)
            self.plans[pid]=plan
            return self.backend.envelope({'status':'await_confirmation','plan':plan})
        plan=self.plans.get(args['plan_id'])
        if not plan or not plan['approved']:raise ValueError('Human confirmation required; no outputs created')
        if plan['executed']:raise ValueError('Already executed; reuse saved outputs')
        if hashlib.sha256(self.source.read_bytes()).hexdigest()!=plan['source_sha256']:raise ValueError('Result source changed')
        if plan['operations']==['retry_interpretation']:
            from .interpretation_retry import retry
            from .interpretation import scientific_hashes
            if scientific_hashes(self.run)!=plan['scientific_sha256']:raise ValueError('Saved report changed after approval')
            plan['executed']=True
            options=self.interpretation_options or {}
            receipt=retry(self.run,plan['output'],options.get('model',self.model),options.get('timeout',100))
            return self.backend.envelope({'status':'complete' if receipt['interpretation']['status']=='complete' else 'completed_with_warnings',
                                          'output':plan['output'],'receipt':receipt})
        if plan.get('input_sha256'):
            from .selected_report import source_hashes
            if source_hashes(self.run)!=plan['input_sha256']:raise ValueError('Saved input tables/config changed after approval; create a new plan')
        out=Path(plan['output']);out.mkdir(parents=True,exist_ok=False);plan['executed']=True
        # The plan's frozen scope controls execution, even after chat selection changes.
        scope=copy.deepcopy(self.scope);self.backend.scope=copy.deepcopy(plan['scope'])
        try:
            if 'write_report' in plan['operations']:
                from .selected_report import build as build_selected
                delivered=out/'report_export'
                build_selected(self.run,plan['scope'],delivered,self.rscript)
                # The selected data manifest, not the old full report, is the report contract.
                manifest=json.loads((delivered/'scope_manifest.json').read_text())
                manifest['plan_id']=plan['plan_id'];manifest['random_selection']=plan.get('random_selection')
                (delivered/'scope_manifest.json').write_text(json.dumps(manifest,indent=2))
                (delivered/'provenance/selected_plan.json').write_text(json.dumps(plan,indent=2))
                if plan.get('web_owner'):
                    from urllib.parse import quote
                    manifest['retry_url']='/?retry_report='+quote('/artifact/'+str(delivered.relative_to(self.session.parent)/'report.html'),safe='')
                    (delivered/'scope_manifest.json').write_text(json.dumps(manifest,indent=2))
                options=self.interpretation_options if self.interpretation_options is not None else {'enabled':bool(self.model)}
                if options.get('enabled',False) and plan.get('include_interpretation',True):
                    from .interpretation import generate
                    generate(delivered,model=options.get('model',self.model),effort=options.get('effort','medium'),timeout=options.get('timeout',100))
                else:
                    from .report_view import rerender
                    rerender(delivered)
                from .report_view import archives
                archives(delivered)
                artifacts=[str(p) for p in delivered.rglob('*') if p.is_file()]
            elif self.kind=='smartseq':artifacts=self.execute_smart(plan,out)
            else:artifacts=self.backend.execute(plan,out)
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
