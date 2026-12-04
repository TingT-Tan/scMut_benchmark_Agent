"""Registered workspace tools; trusted confirmation is outside the model API."""
import copy,hashlib,json,os,shutil,subprocess,sys,threading,time,uuid,signal
from pathlib import Path
from .safety import SafeFS,BoundaryError,within
from .inputs import check_inputs,snapshot_result,dump
from ..analysis_tools import spec
from ..scoped_tools import UnifiedTools

ROOT=Path(__file__).resolve().parents[2]
CHECK={k:{'type':'string'} for k in ['config_path','result_path','calls_manifest','truth_manifest','fasta','sdf','cells_manifest']}
CHECK.update({k:{'type':'array','items':{'type':'string'}} for k in ['samples','references']})
CHECK.update({'expected_patients':{'type':'integer','minimum':1},'expected_level':{'type':'string','enum':['pool','celltype','cell']},'analysis_mode':{'type':'string','enum':['benchmark','concordance']},'callers':{'type':'array','items':{'type':'string'}},'reference_labels':{'type':'object','additionalProperties':{'type':'string'}}})
SELECT={k:{'type':'array','items':{'type':'string'}} for k in ['samples','patients','callers','references','cell_types']};SELECT['cells']={'anyOf':[{'type':'array','items':{'type':'string'}},{'type':'null'}]}
TOOLS=[spec('discover_data','Scan only the selected authorized working directory. Return config/manifest/result candidates and missing-mapping notices; no filename-based pairing.'),spec('check_inputs','Validate original inputs with optional explicit samples/callers/references subsets. Resolve unique case-insensitive labels (P4 is an exact manifest alias); write separate snapshot configs. No need for a user-created subset config. Snapshot authorized inputs before frozen validators. Missing/conflicting mapping stops; no silent subset or fallback.',CHECK),spec('create_plan','Generate an immutable reproducible config and human-reviewable plan from the last successful check. No benchmark before approval.',{'check_id':{'type':'string'},'reason':{'type':'string'}},['check_id','reason']),spec('execute_plan','Start only a trusted-user-confirmed workspace or fixed-plot plan. Cannot approve plans.',{'plan_id':{'type':'string'}},['plan_id']),spec('job_status','Read actual job progress. Do not poll repeatedly within a model turn; UI polls without model calls.'),spec('inspect_scope','Inspect active completed result metadata and available selectors.'),spec('select_scope','Select active-run sample/patient/cell/caller/reference scope. Omitted fields persist; cell_types never become independent patients.',SELECT),spec('query_results','Query actual active-run results. Smart large cell details paginate.',{'detail':{'type':'string','enum':['summary','cells']},'offset':{'type':'integer','minimum':0},'limit':{'type':'integer','minimum':1,'maximum':100}}),spec('compare_results','Compare active-run evidence without changing rules.',{'dimension':{'type':'string','enum':['callers','samples','patients','cells','cell_types','references']}},['dimension']),spec('query_concordance','Read active-run agreement, respecting the saved aggregation policy.'),spec('summary_facts','Read computed caption facts and actual tool evidence from the active run.'),spec('submit_summary','Store a validated evidence-ID summary selection; no free numerical prose or HTML.',{k:{'type':'array','items':{'type':'string'}} for k in ['overview','variant_counts','concordance','performance','reference_sensitivity','limitations']},['overview','variant_counts','concordance','performance','reference_sensitivity','limitations']),spec('propose_analysis','Plan new fixed R figures/report within the active private output; trusted confirmation required.',{'operations':{'type':'array','items':{'type':'string','enum':['plot_precision_recall','plot_f1','plot_jaccard','plot_reference_sensitivity','write_report']}},'reason':{'type':'string'},'include_summary':{'type':'boolean'}},['operations','reason']),spec('finish','Return the complete answer at the depth requested by the user; analytical answers require actual evidence IDs. Ask specific clarifying questions when blocked.',{'kind':{'type':'string','enum':['answer','informational','clarify','insufficient','await_confirmation']},'message':{'type':'string'},'evidence_ids':{'type':'array','items':{'type':'string'}}},['kind','message','evidence_ids'])]

from ..scoped_tools import RETRY_TOOL
TOOLS.append(RETRY_TOOL)

TOOLS += [spec('open_results','READ ONLY: open saved results for queries, no approval/export/benchmark. Omitted followup filters persist; do not reopen on every turn.',{'result_path':{'type':'string'}},['result_path']),spec('choose_random_samples','READ ONLY: select patients without replacement, persist the exact IDs and seed. Repeated calls reuse the same draw unless redraw=true is explicitly requested.',{'count':{'type':'integer','minimum':1,'maximum':200},'seed':{'type':'integer','minimum':0,'maximum':2147483647},'redraw':{'type':'boolean'}},['count'])]

def validate(schema,args):
    if not isinstance(args,dict) or set(args)-set(schema['properties']) or set(schema['required'])-set(args):raise ValueError('Invalid registered tool arguments; allowed fields: '+', '.join(schema['properties'])+'; required: '+', '.join(schema['required']))
    for k,v in args.items():
        rule=schema['properties'][k];typ=rule.get('type')
        if k=='cells' and v is None:continue
        if typ=='string' and (not isinstance(v,str) or len(v)>(32000 if k=='message' else 4000)):raise ValueError('Expected bounded string: '+k)
        if typ=='integer' and (type(v) is not int or v<rule.get('minimum',0) or v>rule.get('maximum',100000)):raise ValueError('Invalid integer: '+k)
        if typ=='boolean' and type(v) is not bool:raise ValueError('Expected boolean')
        if typ=='array' or 'anyOf' in rule:
            if not isinstance(v,list) or len(v)>2000 or any(not isinstance(x,str) for x in v):raise ValueError('Expected bounded string list')
        if typ=='object' and (not isinstance(v,dict) or any(not isinstance(x,str) for x in v.values())):raise ValueError('Expected string mapping')
        if 'enum' in rule and v not in rule['enum']:raise ValueError('Invalid '+k+'; allowed values: '+', '.join(rule['enum']))

class WorkspaceTools:
    def __init__(self,work,session,settings):
        self.work=Path(work);self.session=Path(session);self.settings=settings;self.fs=SafeFS([work]+([settings['reference_root']] if settings.get('reference_root') else []));self.session.mkdir(parents=True,mode=0o700,exist_ok=True)
        self.checks={};self.last_check=None;self.plans={};self.evidence={};self.finished=None;self.delegate=None;self.model=None;self.job=None;self.discovery=None;self.opened_source=None;self.random_selection=None;self.failed_checks={}
        self.source=self.session/'workspace_metadata.json';dump(self.source,{'working_directory':str(work)});self.source_hash=hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.rscript=self.make_bridge()
    @property
    def scope(self):return {'working_directory':str(self.work),'result_selection':copy.deepcopy(self.delegate.scope) if self.delegate else None}
    def envelope(self,result):
        ident='W'+str(len(self.evidence)+1);obj={'evidence_id':ident,'working_directory':str(self.work),**result};self.evidence[ident]=obj;return obj
    def make_bridge(self):
        runtime=self.session/'runtime.json';dump(runtime,{'sif':self.settings['sif'],'session':str(self.session),'code':str(ROOT),'runtime_code':self.settings.get('runtime_code',str(ROOT)),'singularity':self.settings['singularity']})
        wrapper=self.session/'Rscript';wrapper.write_text('#!'+sys.executable+'\nimport sys\nsys.path.insert(0,'+repr(str(ROOT))+')\nfrom scmut_bench_agent.workspace_tools.broker import rbridge\nrbridge('+repr(str(runtime))+')\n');wrapper.chmod(0o700);return str(wrapper)
    def discover(self):
        items=[];configs=[];results=[];manifests=[];blocked=[]
        for p,kind in self.fs.walk(self.work,self.settings['max_files']):
            rel=str(p.relative_to(self.work))
            if kind!='file':blocked.append(rel);continue
            category=None
            if p.name=='results.json' and p.parent.name=='benchmark':results.append(str(p.parent.parent));category='saved_results'
            elif p.suffix=='.json':
                try:
                    data=self.fs.json(p)
                    if isinstance(data,dict) and 'evaluation' in data:configs.append(str(p));category='pipeline_config'
                except (ValueError,UnicodeError):pass
            elif p.suffix.lower() in ('.tsv','.csv'):
                try:
                    header=self.fs.read(p).splitlines()[0].decode();manifests.append({'path':str(p),'columns':header.split('\t')});category='manifest_or_table'
                except (ValueError,UnicodeError,IndexError):pass
            elif p.name.endswith(('.vcf','.vcf.gz')):category='VCF'
            elif p.suffix.lower()=='.bed':category='BED'
            elif p.name.endswith(('.fa','.fasta','.fa.gz','.fasta.gz')):category='FASTA'
            elif any(x.endswith('.sdf') for x in p.parts):category='SDF_component'
            if category:items.append({'path':rel,'kind':category})
        self.discovery={'items':items,'configs':configs,'results':sorted(set(results)),'manifests':manifests,'blocked_symlinks':blocked,'notice':'Pairings, assembly and level require explicit metadata; bare VCF/BED filenames are not a manifest. Existing results are candidates, not proof of compatibility with a different dataset.'}
        datasets=[]
        for candidate in self.discovery['results']:
            cfg_path=Path(candidate)/'benchmark/config.json'
            try:
                cfg=self.fs.json(cfg_path);calls=cfg.get('calls',[]);truths=cfg.get('truths',[])
                datasets.append({'path':candidate,'complete_report':self.fs.is_file(Path(candidate)/'report.html'),'platforms':sorted({c['platform'] for c in calls}),'levels':sorted({c['level'] for c in calls}),'patients':sorted({c['sample'] for c in calls}),'callers':sorted({c['caller'] for c in calls}),'reference_ids':sorted({c['reference_id'] for c in truths}),'cell_types':sorted({c['cell_type'] for c in calls if c.get('cell_type')})})
            except (ValueError,OSError,KeyError):datasets.append({'path':candidate,'metadata':'Unavailable; explicit open_results needed'})
        self.discovery={'datasets':datasets,**self.discovery}
        return self.discovery
    def call(self,name,args):
        definition=next((x for x in TOOLS if x['name']==name),None)
        if definition is None:raise ValueError('Unregistered tool')
        validate(definition['inputSchema'],args)
        if name=='discover_data':return self.envelope(self.discover())
        if name=='open_results':
            source=within(self.work,args['result_path'])
            if self.opened_source==str(source) and self.delegate:
                return self.envelope({'read_only':True,'status':'already_open','scope':self.scope,'note':'Existing selection retained; no plan or output report created'})
            cached=snapshot_result(self.fs,self.work,self.session,self.settings,str(source))
            self.delegate=UnifiedTools(cached['result'],self.session/'result_tools',self.rscript);self.delegate.model=self.model
            self.opened_source=str(source);self.random_selection=None
            self.persist_selection()
            return self.envelope({'read_only':True,'status':'opened','source_run':str(source),'scope':self.scope,'metadata':cached['summary'],'available':self.delegate.available,'note':'Private immutable input cache only; no report/benchmark/plot and no confirmation required'})
        if name=='choose_random_samples':
            if not self.delegate:raise ValueError('Use open_results first; no export confirmation is needed for queries')
            key='patients' if self.delegate.kind=='smartseq' else 'samples';population=self.delegate.scope[key];count=args['count']
            if self.random_selection and not args.get('redraw',False) and self.random_selection['count']==count:
                if 'seed' in args and args['seed']!=self.random_selection['seed']:raise ValueError('A random draw is already frozen; set redraw=true only for an explicitly requested new draw')
                selected=self.random_selection['selected']
            else:
                if count>len(population):raise ValueError('Requested count exceeds current patient population; inspect/reset scope explicitly')
                import random,secrets
                seed=args.get('seed',secrets.randbelow(2147483647));selected=random.Random(seed).sample(sorted(population),count)
                self.random_selection={'count':count,'seed':seed,'selected':selected,'population':population.copy(),'source_sha256':self.delegate.source_hash}
            result=self.delegate.call('select_scope',{key:selected});self.persist_selection()
            return self.envelope({'read_only':True,'random_selection':self.random_selection,'scope':self.scope,'selection_evidence_id':result['evidence_id']})
        if name=='check_inputs':
            self.last_check=None
            from .runtime import request_fingerprint
            request_key=request_fingerprint(self.fs,self.work,self.settings,args)
            if request_key in self.failed_checks:
                return self.envelope({**self.failed_checks[request_key],'cached_failure':True,'snapshot_bytes_written':0})
            self.settings.pop('_active_snapshot',None)
            self.settings.get('_progress',lambda *a:None)('Checking inputs in configured container')
            try:
                if args.get('result_path'):
                    if any(args.get(k) for k in ['config_path','calls_manifest']):raise ValueError('Choose a completed result OR explicit input configuration')
                    result=snapshot_result(self.fs,self.work,self.session,self.settings,args['result_path'])
                    for key,actual in [('expected_patients',result['summary']['patient_count']),('expected_level',result['summary']['level'])]:
                        if key in args and args[key]!=actual:raise ValueError('Requested '+key+' conflicts with the selected saved run; clarify instead of silently filtering')
                else:result=check_inputs(self.fs,self.work,self.session,self.settings,args)
                ident=uuid.uuid4().hex[:12];self.checks[ident]=result;self.last_check=ident
                return self.envelope({'status':'checked','check_id':ident,'kind':result['kind'],'summary':result['summary'],'snapshot_bytes':sum(r['bytes'] for r in result['records'] if not r.get('read_only_reference')),'reference_bytes_read_only':sum(r['bytes'] for r in result['records'] if r.get('read_only_reference'))})
            except (ValueError,OSError,KeyError,TypeError,AttributeError) as exc:
                from .runtime import cleanup_failed
                diagnostic=cleanup_failed(self.session,self.settings,exc)
                error={'status':'validation_failed','error':str(exc),'errors':getattr(exc,'errors',[{'code':'input_validation','message':str(exc)}]),'diagnostics':diagnostic,'retryable':False,'action':'Stop and show the concrete error. Do not retry check_inputs until the user changes the input or runtime configuration.'}
                self.failed_checks[request_key]=error
                return self.envelope(error)
        if name=='create_plan':
            check=self.checks.get(args['check_id'])
            if not check or args['check_id']!=self.last_check:raise ValueError('A successful current input check is required')
            if check['kind']=='reuse':raise ValueError('Saved-result query needs open_results, not a reuse/export plan. For output use open_results, select_scope, then propose_analysis(write_report).')
            pid=uuid.uuid4().hex[:12];folder=self.session/'plans'/pid;folder.mkdir(parents=True);output=self.session/'jobs'/pid/'raw'
            if check['kind']=='benchmark':
                spec=json.loads(Path(check['container_config']).read_text());spec['output']='/job/'+str(output.relative_to(self.session));dump(folder/'config.json',spec)
                config=spec
            else:
                config={'operation':'report','run':'/job/'+str(Path(check['result']).relative_to(self.session)),'out':'/job/'+str(output.relative_to(self.session))};dump(folder/'config.json',config)
            plan={'plan_id':pid,'kind':check['kind'],'check_id':args['check_id'],'reason':args['reason'],'summary':check['summary'],'input_sources':check['records'],'output':str(self.session/'jobs'/pid),'confirmation_covers_all':True,'deliverables':['input checks','fresh RTG' if check['kind']=='benchmark' else 'saved report','fixed R plots','complete HTML','configured API interpretation'],'figures':['Existing fixed variant-count, concordance, reference-specific PR/F1 and applicable reference-comparison figures'],'configuration':config,'config_sha256':hashlib.sha256((folder/'config.json').read_bytes()).hexdigest(),'approved':False,'executed':False}
            if check['kind']=='benchmark':
                metadata=Path(check['container_config']).parent/'evaluation.json'
                plan['evaluation_parameters']=json.loads(metadata.read_text())
                plan['review_files']=[{'name':'Pipeline config','path':str(folder/'config.json')},{'name':'Evaluation parameters','path':str(metadata)}]
            else:plan['review_files']=[{'name':'Report export config','path':str(folder/'config.json')}]
            self.plans[pid]=plan;dump(folder/'plan.json',plan);return self.envelope({'status':'await_confirmation','plan':plan})
        if name=='execute_plan':
            if args['plan_id'] not in self.plans:
                if self.delegate:
                    self.delegate.interpretation_options={'enabled':self.settings.get('llm_summary',False),'model':self.settings.get('model'),'effort':self.settings.get('reasoning_effort'),'timeout':self.settings.get('interpretation_timeout',100)}
                    try:return self.delegate.call(name,args)
                    except ValueError as exc:
                        plan=self.delegate.plans.get(args['plan_id'])
                        if not plan or not plan['executed']:raise
                        diagnostics={}
                        folder=within(self.session,plan['output'])
                        for file in [folder/'failure.txt',*folder.glob('*.log')]:
                            if file.is_file():
                                with SafeFS([self.session]).open(file) as stream:
                                    stream.seek(0,2);size=stream.tell();stream.seek(max(0,size-4000));diagnostics[file.name]=stream.read().decode(errors='replace')
                        return self.envelope({'status':'failed','error':str(exc),'diagnostics':diagnostics,'output':str(folder)})
                raise ValueError('Unknown plan')
            plan=self.plans[args['plan_id']]
            if not plan['approved']:raise ValueError('Trusted user confirmation required')
            if plan['executed']:raise ValueError('Plan already executed; reuse the current job')
            if self.job and self.job['status']=='running':raise ValueError('One execution at a time')
            path=self.session/'plans'/plan['plan_id']/'config.json'
            if hashlib.sha256(path.read_bytes()).hexdigest()!=plan['config_sha256']:raise ValueError('Approved configuration changed')
            plan['executed']=True;self.job={'job_id':plan['plan_id'],'status':'running','stage':'Starting the existing CLI','output':plan['output'],'progress':[]}
            threading.Thread(target=self.worker,args=(copy.deepcopy(plan),),daemon=True).start();return self.envelope({'job':copy.deepcopy(self.job)})
        if name=='job_status':return self.envelope({'job':copy.deepcopy(self.job)})
        if name=='finish':
            valid=set(self.evidence)|(set(self.delegate.evidence) if self.delegate else set())
            if any(e not in valid for e in args['evidence_ids']):raise ValueError('Unknown evidence ID')
            if args['kind']=='answer' and not args['evidence_ids']:raise ValueError('Analytical answer needs actual tool evidence')
            self.finished=args;return self.envelope({'completion':args})
        if not self.delegate:raise ValueError('No completed active run; discover/check/plan and wait for confirmed execution first')
        if name=='query_results' and self.delegate.kind!='smartseq' and args.get('detail','summary')=='summary':args={}
        if name=='select_scope' and 'references' in args:args={**args,'references':[self.delegate.labels.get(v,v) for v in args['references']]}
        if name=='select_scope' and self.delegate.kind!='smartseq' and 'patients' in args:args={('samples' if k=='patients' else k):v for k,v in args.items()}
        self.delegate.interpretation_options={'enabled':self.settings.get('llm_summary',False),'model':self.settings.get('model'),'effort':self.settings.get('reasoning_effort'),'timeout':self.settings.get('interpretation_timeout',100)}
        result=self.delegate.call(name,args)
        if name=='inspect_scope':result['execution']='This workspace supports fresh RTG via check_inputs/create_plan/confirmed execute_plan; saved-result queries remain read-only.'
        if name in ('query_results','compare_results') and hasattr(self.delegate,'backend'):self.computed_comparisons(result)
        if name=='select_scope':self.persist_selection()
        if name in ('propose_analysis','propose_interpretation_retry'):
            plan=self.delegate.plans[result['plan']['plan_id']];plan['web_owner']=self.session.name;plan['random_selection']=copy.deepcopy(self.random_selection)
            folder=self.session/'plans'/plan['plan_id'];folder.mkdir(parents=True);dump(folder/'plan.json',plan)
            self.persist_selection()
        return result
    def persist_selection(self):
        dump(self.session/'current_selection.json',{'source_run':self.opened_source,'source_sha256':self.delegate.source_hash if self.delegate else None,'scope':self.scope,'random_selection':self.random_selection})
    def computed_comparisons(self,result):
        from itertools import combinations
        rows=result.get('summary',result.get('summaries',[]))
        selected=self.delegate.backend.selected();groups={}
        for row in rows:
            ref=row.get('reference',self.delegate.labels.get(row.get('reference_id'),row.get('reference_id')))
            groups.setdefault((row.get('cell_type'),ref),[]).append(row)
        from ..references import direction, pair_info
        reference_pair=self.delegate.backend.reference_pair()
        ref_info=pair_info(reference_pair,self.delegate.labels)
        output=[]
        for (ct,ref),rr in groups.items():
            raw_all=[r for r in selected if r.get('cell_type')==ct and self.delegate.labels.get(r['reference_id'],r['reference_id'])==ref]
            raw=raw_all
            if hasattr(self.delegate.backend,'policy'):
                from ..smartseq_stats import eligible
                raw=[r for r in raw_all if eligible(r,self.delegate.backend.policy)]
            callers=sorted(self.delegate.scope['callers'])
            evaluated=[{(r['sample'],r['unit']) for r in raw_all if r['caller']==c} for c in callers]
            defined=[{(r['sample'],r['unit']) for r in raw if r['caller']==c and r.get('f1') is not None} for c in callers]
            applicable=len(callers)>=2 and bool(defined[0]) and all(v==defined[0] for v in defined) and all(v==evaluated[0] for v in evaluated)
            ranked=sorted([r for r in rr if r.get('f1') is not None],key=lambda r:(-r['f1'],r['caller'])) if applicable else []
            item={'cell_type':ct,'reference':ref,'ranking_applicable':applicable,'f1_ranks':[{'caller':r['caller'],'rank':1+sum(o['f1']>r['f1'] for o in ranked),'f1':r['f1']} for r in ranked],'differences':[]}
            for a,b in combinations(sorted(rr,key=lambda r:r['caller']),2):
                delta={'left':a['caller'],'right':b['caller'],'direction':a['caller']+' minus '+b['caller']}
                for m in ['precision','recall','f1']:
                    pops=[{(r['sample'],r['unit']) for r in raw if r['caller']==c and r.get(m) is not None} for c in [a['caller'],b['caller']]]
                    valid=bool(pops[0]) and pops[0]==pops[1] and a.get(m) is not None and b.get(m) is not None
                    delta['delta_'+m+'_pp']=100*(a[m]-b[m]) if valid else None
                item['differences'].append(delta)
            from ..scientific_facts import metric_ranks
            item['metric_ranks']={m:metric_ranks(rr,m,lambda c,k:{(r['sample'],r['unit']) for r in raw if r['caller']==c and r.get(k) is not None}) for m in ['precision','recall','f1']}
            item['reference_delta_direction']=ref_info['direction']
            output.append(item)
        result['computed_comparisons']=output
        pairs=result.get('patient_changes',result.get('paired_rows',[]));delta_groups={}
        for row in pairs:delta_groups.setdefault((row.get('cell_type'),row['caller']),[]).append(row)
        result['reference_delta_facts']=[{'cell_type':ct,'caller':caller,**ref_info,'unit':'percentage points',
             **{'delta_'+m+'_pp':sum(v)/len(v) if v else None for m in ['precision','recall','f1'] for v in [[x['delta_'+m+'_pp'] for x in rr if x.get('delta_'+m+'_pp') is not None]]},
             'paired_patients':len({x['sample'] for x in rr})} for (ct,caller),rr in delta_groups.items()]

    def approve(self,pid):
        if pid in self.plans:
            if self.plans[pid]['executed']:raise ValueError('Plan already executed')
            self.plans[pid]['approved']=True;return
        if self.delegate and pid in self.delegate.plans:return self.delegate.approve(pid)
        raise ValueError('Unknown session plan')
    def worker(self,plan):
        check=self.checks[plan['check_id']];job=Path(plan['output']);job.mkdir(parents=True,exist_ok=False);log=job/'execution.log'
        start=time.monotonic(); self.job['phases']={k:'pending' for k in ['benchmark','fixed_r','html','interpretation','packaging']};self.job['stage_history']=[]
        def stage(text):
            self.job['stage']=text
            if text=='Generating AI interpretations':self.job['phases']['interpretation']='running'
            if text=='Packaging results':self.job['phases']['packaging']='running'
            self.job['elapsed_seconds']=time.monotonic()-start
            self.job['stage_history'].append({'stage':text,'seconds':self.job['elapsed_seconds']})
            dump(job/'web_outcome.json',self.job)
            self.settings.get('_progress',lambda *a:None)(text)
        stage('Running benchmark computation')
        self.job['phases']['benchmark']='running'
        try:
            # Detect private snapshot changes before passing paths to the fixed CLI.
            from .runtime import verify
            verify(check['records'],self.work,self.settings.get('reference_root'))
            args=container_command({**self.settings,'reference_binds':check.get('reference_binds',[])},self.session)
            if plan['kind']=='benchmark':args+=['run','--config','/job/plans/'+plan['plan_id']+'/config.json']
            else:args+=['report','--run',plan['configuration']['run'],'--out',plan['configuration']['out']]
            dump(job/'command.json',{'argv':args,'shell':False})
            with log.open('w') as stream:
                process=subprocess.Popen(args,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
                deadline=time.monotonic()+self.settings['job_timeout'];last_count=-1;last_scan=0;plots_announced=False
                while process.poll() is None:
                    if time.monotonic()>deadline:
                        os.killpg(process.pid,signal.SIGTERM)
                        try:process.wait(timeout=10)
                        except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait()
                        raise RuntimeError('Execution timeout')
                    self.job['progress']=log.read_text(errors='replace').splitlines()[-15:]
                    if not plots_announced and 'Fixed R plots and static report' in self.job['progress']:
                        self.job['phases'].update(benchmark='complete',fixed_r='running');stage('Generating fixed R figures and base HTML report');plots_announced=True
                    if time.monotonic()-last_scan>2:
                        count=len(list((job/'raw/benchmark/backend').glob('*/rtg/summary.txt')));last_scan=time.monotonic()
                        if count!=last_count:
                            self.settings.get('_progress',lambda *a:None)('RTG completed '+str(count)+'/'+str(plan['summary']['RTG_tasks']));last_count=count
                    time.sleep(.3)
                if process.returncode:raise RuntimeError('Existing CLI failed; see execution log')
            verify(check['records'],self.work,self.settings.get('reference_root'))
            self.job['phases'].update(benchmark='complete',fixed_r='complete',html='running')
            stage('Building selected HTML report with fixed R figures')
            from ..saved_report import export
            raw=job/'raw';selection=None
            saved=Path(check.get('result',''))/'provenance/validated_summary.json'
            if check['kind']=='reuse' and saved.is_file():selection=json.loads(saved.read_text())
            if plan['kind']=='benchmark':
                from ..selected_report import build
                from ..interpretation import generate
                scope=UnifiedTools(raw,job/'report_query',self.rscript).scope
                build(raw,scope,job/'report',self.rscript)
                self.job['phases'].update(html='complete',interpretation='running')
                count=len(list((raw/'benchmark/backend').glob('*/rtg/summary.txt')))
                dump(job/'report/provenance/benchmark_lineage.json',{'original_benchmark_rtg_tasks':count,'report_generation_rtg_tasks':0,'interpretation_retry_rtg_tasks':0,'evidence':str(raw/'benchmark/backend')})
                ai=generate(job/'report',model=self.settings.get('model'),effort=self.settings.get('reasoning_effort'),timeout=self.settings.get('interpretation_timeout',100),progress=stage) if self.settings['llm_summary'] else {'status':'disabled'}
                status={'summary':ai['status']}
                self.job['phases']['interpretation']='complete' if ai['status']=='complete' else 'disabled' if ai['status']=='disabled' else 'failed'
                if ai.get('error'):self.job['interpretation_error']=ai['error']
                self.job['phases']['packaging']='complete'
            else:status=export(raw,job/'report',selection=selection,llm_summary=self.settings['llm_summary'] and selection is None)
            data=json.loads((job/'report/benchmark/results.json').read_text())
            if any(r.get('mode')=='reference' for r in data['per_sample']):self.delegate=UnifiedTools(job/'report',self.session/'result_tools',self.rscript)
            else:
                from .concordance import StoredConcordance
                self.delegate=StoredConcordance(job/'report')
            self.delegate.model=self.model
            self.job.update(status='complete',overall='completed_with_warnings' if status['summary']=='unavailable' else 'complete',stage='Job completed',report=str(job/'report/report.html'),summary=status['summary'],progress=log.read_text(errors='replace').splitlines()[-15:])
            stage('Job completed'+(' with warnings: AI interpretation failed; use scmut interpret to retry' if status['summary']=='unavailable' else ''))
            self.settings.get('_progress',lambda *a:None)('Report: '+str(job/'report/report.html'))
        except Exception as exc:
            self.job.update(status='failed',stage='Execution stopped',error=str(exc));dump(job/'failure.json',{'error_type':type(exc).__name__,'error':str(exc)})
        dump(job/'web_outcome.json',self.job)

def container_command(settings,session):
    cmd=[settings['singularity'],'exec','--cleanenv','--containall','--bind',settings['runtime_code']+':/app:ro','--bind',str(session)+':/job:rw']
    staging=Path(session)/'staging';staging.mkdir(exist_ok=True)
    cmd+=['--bind',str(staging)+':/job/staging:ro']
    for source,target in settings.get('reference_binds',[]):
        if any(x in source for x in [':','\n','\r']):raise ValueError('Unsupported reference bind path')
        cmd+=['--bind',source+':'+target+':ro']
    return cmd+['--pwd','/app','--env','PYTHONPATH=/app',settings['sif'],'python3','-m','scmut_bench_agent']

def rbridge(runtime):
    s=json.loads(Path(runtime).read_text());converted=[]
    for arg in sys.argv[1:]:
        if arg.startswith('/'):
            p=Path(arg);code=Path(s['code']);job=Path(s['session'])
            if p==job or job in p.parents:arg='/job/'+str(p.relative_to(job))
            elif p==code or code in p.parents:arg='/app/'+str(p.relative_to(code))
            else:raise ValueError('R adapter path outside trusted code/session')
        converted.append(arg)
    cmd=[s['singularity'],'exec','--cleanenv','--containall','--bind',s.get('runtime_code',s['code'])+':/app:ro','--bind',s['session']+':/job:rw','--pwd','/app',s['sif'],'Rscript',*converted]
    raise SystemExit(subprocess.call(cmd))
