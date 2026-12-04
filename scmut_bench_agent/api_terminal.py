"""Terminal front end for the same bounded API agent and registered tools."""
import json,os,shutil,uuid,threading,time

def progress(text):
    print('\n[stage] '+text,flush=True)
    # Redisplay typed input where GNU readline is available; no polling/API work.
    try:
        import sys,readline
        if sys.stdin.isatty():
            print('You> '+readline.get_line_buffer(),end='',flush=True)
    except ImportError:pass

from pathlib import Path
from .api_agent import APIAgent,APITransport,INSTRUCTIONS

class ResultTools:
    """Run-bound API adapter adds only the existing Web computed comparisons."""
    def __init__(self,delegate):self.delegate=delegate
    def __getattr__(self,name):return getattr(self.delegate,name)
    @property
    def finished(self):return self.delegate.finished
    @finished.setter
    def finished(self,value):self.delegate.finished=value
    @property
    def model(self):return self.delegate.model
    @model.setter
    def model(self,value):self.delegate.model=value
    def call(self,name,args):
        result=self.delegate.call(name,args)
        if name in ('query_results','compare_results'):
            from .workspace_tools.broker import WorkspaceTools
            WorkspaceTools.computed_comparisons(self,result)
        return result

def create(args):
    if getattr(args,'api_env',None):
        from .api_agent import load_api_env
        load_api_env(args.api_env)
    transport=APITransport(args.base_url,args.model,effort=args.reasoning_effort)
    # Passed into report worker subprocesses; only nonsecret connection settings.
    os.environ['SCMUT_API_BASE_URL']=transport.base_url
    os.environ['SCMUT_API_MODEL']=transport.model
    if args.reasoning_effort:os.environ['SCMUT_API_REASONING_EFFORT']=args.reasoning_effort
    else:os.environ.pop('SCMUT_API_REASONING_EFFORT',None)
    if args.workspace:
        if not args.settings:raise ValueError('--workspace requires --settings (authorized roots, separate output_root, SIF)')
        s=json.loads(args.settings.read_text());allowed={'allowed_roots','output_root','sif','singularity','snapshot_bytes','max_files','job_timeout','llm_summary','interpretation_timeout','reference_root','reference_override'}
        if not isinstance(s,dict) or not {'allowed_roots','output_root','sif'}<=set(s):raise ValueError('Workspace settings require allowed_roots, output_root and sif')
        if set(s)-allowed:raise ValueError('Unknown workspace setting; API credentials belong in the environment')
        from .workspace_tools.safety import SafeFS
        work=args.workspace.resolve();fs=SafeFS(s['allowed_roots']);fs.root_for(work)
        out=Path(s['output_root']).absolute()
        if any(out==Path(p) or Path(p) in out.parents or out in Path(p).parents for p in s['allowed_roots']):raise ValueError('Output root must be separate from authorized inputs')
        # Descriptor walk rejects symlinked output ancestors before creation.
        for p in [out,*out.parents]:
            if p.is_symlink():raise ValueError('Symlinked output root is not allowed')
        sif=Path(s['sif']).absolute()
        if not sif.is_file():raise ValueError('Missing existing Singularity image')
        s={**{'snapshot_bytes':268435456,'max_files':5000,'job_timeout':1200,'llm_summary':True,'interpretation_timeout':100},**s,'singularity':shutil.which(s.get('singularity','singularity')),'sif':str(sif),'runtime_code':str(Path(__file__).resolve().parents[1]),'model':transport.model,'reasoning_effort':args.reasoning_effort}
        if not s['singularity']:raise ValueError('Singularity executable is required for workspace execution')
        for key in ['snapshot_bytes','max_files','job_timeout','interpretation_timeout']:
            if type(s[key]) is not int or s[key]<1:raise ValueError('Invalid bounded setting: '+key)
        s['_progress']=progress
        session=out/uuid.uuid4().hex;session.mkdir(parents=True,mode=0o700)
        from .workspace_tools.broker import WorkspaceTools,TOOLS
        tools=WorkspaceTools(work,session,s);definitions=TOOLS;instructions=INSTRUCTIONS
    else:
        from .scoped_tools import UnifiedTools
        from .unified_agent import EXTRA,GENERAL_INSTRUCTIONS,SMART_INSTRUCTIONS
        run=args.run.resolve();session=(args.session_dir or run.parent/'agent_sessions')/uuid.uuid4().hex
        rscript=args.rscript
        if getattr(args,'sif',None):
            from types import SimpleNamespace
            from .workspace_tools.broker import WorkspaceTools
            image=args.sif.resolve()
            if not image.is_file() or not shutil.which('singularity'):raise ValueError('Existing SIF and Singularity are required')
            session.mkdir(parents=True,mode=0o700,exist_ok=True)
            bridge=SimpleNamespace(session=session,settings={'sif':str(image),'singularity':shutil.which('singularity'),'runtime_code':str(Path(__file__).resolve().parents[1])})
            rscript=WorkspaceTools.make_bridge(bridge)
        tools=UnifiedTools(run,session,rscript);tools.interpretation_options={'enabled':True,'model':transport.model,'effort':args.reasoning_effort,'timeout':100}
        definitions=tools.schemas;instructions=(SMART_INSTRUCTIONS if tools.kind=='smartseq' else GENERAL_INSTRUCTIONS)+EXTRA+' This independent API result agent exports selected-scope reports; write_report does not require submit_summary first. No fresh RTG in run-bound mode; use --workspace for original inputs.'
    if not args.workspace:tools=ResultTools(tools)
    return APIAgent(tools,definitions,instructions,session,transport)

def terminal(args):
    from .terminal_frontend import terminal as present
    return present(args, create)
