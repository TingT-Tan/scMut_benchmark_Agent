"""CLI launch defaults only; explicit metadata and frozen validators stay authoritative."""
import json
import os
import shutil
import uuid
from pathlib import Path
from .workspace_tools.safety import SafeFS


def reference_directory(path):
    root = Path(os.path.abspath(Path(path).expanduser()))
    fs = SafeFS([root])
    for name in ('genome.fa', 'genome.fa.fai'):
        with fs.open(root / name) as f:
            if not f.read(1):
                raise ValueError('Empty reference component: ' + name)
    with fs.open(root / 'genome.sdf', directory=True):
        pass
    index = fs.read(root / 'genome.fa.fai').decode().splitlines()
    names = set()
    size = (root / 'genome.fa').stat().st_size
    for line in index:
        fields = line.split('\t')
        try:
            name = fields[0]
            length, offset, bases, width = map(int, fields[1:5])
            last = offset + ((length-1)//bases)*width + (length-1)%bases
            valid = len(fields) >= 5 and name not in names and length > 0 and offset >= 0 and width >= bases > 0 and last < size
        except (ValueError, IndexError, ZeroDivisionError):
            valid = False
        if not valid:
            raise ValueError('Invalid or out-of-range FASTA index entry')
        names.add(name)
    # RTG and the existing input inspector validate the contents in-container.
    # This launch check makes no genome-build or FASTA/SDF identity inference.
    with fs.open(root / 'genome.sdf' / 'mainIndex') as f:
        if not f.read(1):
            raise ValueError('Empty SDF mainIndex')
    for _, kind in fs.walk(root / 'genome.sdf', max_files=10000, max_depth=30):
        if kind != 'file':
            raise ValueError('Symlinked reference components are forbidden')
    return root


def prepare(args):
    """Resolve runtime settings before connecting to a model. Never load/log a key."""
    if not args.api_env:
        default = Path.home() / '.config/scmut/api.env'
        if default.is_file():
            args.api_env = default
    if args.backend != 'api' or not args.workspace:
        return
    work = Path(os.path.abspath(args.workspace.expanduser()))
    fs = SafeFS([work])
    args.workspace = work
    explicit = args.settings is not None
    settings = fs.json(args.settings) if explicit and args.settings.is_relative_to(work) else (
        json.loads(args.settings.read_text()) if explicit else {})
    if not isinstance(settings, dict):
        raise ValueError('Workspace settings must be an object')
    ref = args.reference or settings.get('reference_root') or os.environ.get('SCMUT_REFERENCE')
    if not ref and fs.is_dir(work / 'reference'):
        ref = work / 'reference'
    if ref:
        settings['reference_root'] = str(reference_directory(ref))
    # An explicit option replaces the pair together. Environment resources are
    # fallbacks and do not override paths in an existing evaluation.json.
    if args.reference:
        settings['reference_override'] = True
    sif = args.sif or settings.get('sif') or os.environ.get('SCMUT_SIF')
    if not sif:
        raise ValueError('Set SCMUT_SIF or pass --sif (or supply explicit --settings)')
    settings['sif'] = str(Path(sif).expanduser().absolute())
    if not Path(settings['sif']).is_file():
        raise ValueError('SIF file not found')
    if not settings.get('singularity'):
        settings['singularity'] = shutil.which('apptainer') or shutil.which('singularity')
    if not settings['singularity']:
        raise ValueError('Apptainer or Singularity is required')
    settings.setdefault('allowed_roots', [str(work)])
    settings.setdefault('output_root', str(work.with_name(work.name + '_scmut_outputs')))
    for key, value in {'snapshot_bytes':268435456, 'max_files':5000,
                       'job_timeout':1200, 'llm_summary':True,
                       'interpretation_timeout':100}.items():
        settings.setdefault(key, value)
    SafeFS(settings['allowed_roots']).root_for(work)
    out = Path(settings['output_root']).absolute()
    for root in [Path(p).absolute() for p in settings['allowed_roots']] + ([Path(settings['reference_root'])] if ref else []):
        if out == root or root in out.parents or out in root.parents:
            raise ValueError('Output root must be separate from inputs and reference')
    for p in [out, *out.parents]:
        if p.is_symlink():
            raise ValueError('Symlinked output root is not allowed')
    # Existing config/evaluation files always remain unchanged. More complex
    # layouts and Smart-seq2 retain their explicit, tested configuration policy.
    if not explicit and not fs.is_file(work / 'config.json'):
        if fs.is_file(work / 'evaluation.json'):
            raise ValueError('evaluation.json exists without config.json; supply the explicit pipeline config')
        calls = fs.table(work / 'calls.tsv')
        fs.table(work / 'truths.tsv')
        kinds = {(r.get('platform'), r.get('level')) for r in calls}
        if kinds not in ({('10x','pool')}, {('10x','celltype')}):
            raise ValueError('Smart-seq2 or mixed metadata requires the existing explicit config.json and cell policy')
        if not ref:
            raise ValueError('Provide --reference, SCMUT_REFERENCE or workspace/reference for automatic configuration')
        root = Path(settings['reference_root'])
        ev = {'manifest':'calls.tsv', 'truth_manifest':'truths.tsv',
              'fasta':str(root/'genome.fa'), 'sdf':str(root/'genome.sdf'),
              'backend':'rtg', 'filter':'PASS_or_dot', 'evaluation_mode':'record-alt',
              'max_steps':8, 'variation_threshold':0.2, 'backend_memory':'1G',
              'backend_threads':1, 'backend_timeout':600}
        spec = {'evaluation':'evaluation.json', 'output':str(out/'run'), 'rscript':'Rscript'}
        for name, value in [('evaluation.json', ev), ('config.json', spec)]:
            with (work/name).open('x') as f:
                json.dump(value, f, indent=2)
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest = out/'launches'/uuid.uuid4().hex
    dest.mkdir(parents=True, mode=0o700)
    args.settings = dest/'settings.resolved.json'
    args.settings.write_text(json.dumps(settings, indent=2)+'\n')
    args.settings.chmod(0o600)
    # Evidence-only copy; check_inputs still rereads and validates the real config.
    if fs.is_file(work/'config.json'):
        spec = fs.json(work/'config.json')
        (dest/'config.source.json').write_text(json.dumps(spec, indent=2))
    return settings


def inspect_reference(settings, session):
    """Container metadata compatibility only; never infer build from names."""
    import subprocess
    from .workspace_tools.broker import container_command
    root = reference_directory(settings['reference_root'])
    fs = SafeFS([root])
    expected = {f.split('\t')[0]:int(f.split('\t')[1])
                for f in fs.read(root/'genome.fa.fai').decode().splitlines()}
    bound = {**settings, 'reference_binds':[[str(root), '/launch-reference']]}
    command = container_command(bound, Path(session))[:-3] + [
        'rtg', 'sdfstats', '--lengths', '/launch-reference/genome.sdf']
    result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    Path(session,'reference_check.log').write_text(result.stdout+'\n'+result.stderr)
    if result.returncode:
        raise ValueError('SDF could not be read by container RTG; see reference_check.log')
    lengths = result.stdout.split('Sequence lengths:',1)
    actual = {}
    if len(lengths)==2:
        for line in lengths[1].strip().splitlines():
            fields=line.split('\t')
            if len(fields)==2:
                actual[fields[0]]=int(fields[1])
    if actual != expected:
        raise ValueError('FAI and SDF sequence names/lengths differ; see reference_check.log')
    Path(session,'reference_check.json').write_text(json.dumps({
        'status':'metadata_compatible', 'sequences':expected,
        'scope':'FAI bounds and SDF sequence names/lengths; not a full sequence or assembly identity proof'},indent=2))
