"""Saved-result delivery only. No VCF inspection or evaluator imports."""
import base64,hashlib,html,json,shutil,subprocess,zipfile
from pathlib import Path
from .presentation import table,write_tsv


def level(run):
    run=Path(run);cfg=json.loads((run/'benchmark/config.json').read_text())
    kinds={(r.get('platform'),r.get('level')) for r in cfg['calls']}
    if len(kinds)!=1:raise ValueError('A homogeneous saved run is required')
    platform,unit=next(iter(kinds))
    if (platform,unit)==('Smart-seq2','cell'):return 'smartseq'
    if unit in ('pool','celltype'):return unit
    raise ValueError('Unsupported saved result level')


def copy_saved(run,out):
    """Copy portable report assets, not raw inputs, RTG work or chat history."""
    run,out=Path(run).resolve(),Path(out).resolve()
    if out.exists():raise ValueError('Output exists; choose a new directory')
    out.mkdir(parents=True)
    def copy_part(src,dest):
        dest.mkdir(exist_ok=True)
        for p in src.iterdir():
            if p.is_symlink():raise ValueError('Symlink in saved report assets')
            if p.is_file() and p.suffix.lower() in ('.tsv','.csv','.json','.txt','.log','.R','.png','.pdf','.html'):
                shutil.copy2(p,dest/p.name)
            elif p.is_dir() and p.name not in ('backend','cells','analyses','analysis_sessions','chat_sessions','downloads','__pycache__'):
                copy_part(p,dest/p.name)
    for name in ('tables','figures','provenance','cell_types'):
        if (run/name).is_dir():copy_part(run/name,out/name)
    (out/'benchmark').mkdir()
    for name in ('config.json','results.json','findings.json','plan.json'):
        if (run/'benchmark'/name).exists():shutil.copy2(run/'benchmark'/name,out/'benchmark'/name)
    for name in ('pipeline_config.json','pipeline_outcome.json','report.html'):
        if (run/name).is_file():shutil.copy2(run/name,out/name)
    if not (out/'report.html').is_file():raise ValueError('Saved complete base report is required')
    return out


def archives(out):
    """Rebuild only download targets already advertised by the fixed report."""
    from html.parser import HTMLParser
    out=Path(out)
    class Links(HTMLParser):
        links=[]
        def handle_starttag(self,tag,attrs):
            if tag=='a':self.links.append(dict(attrs).get('href',''))
    parser=Links();parser.feed((out/'report.html').read_text())
    for link in sorted(set(parser.links)):
        if not link.endswith('.zip'):continue
        dest=(out/link).resolve()
        if out.resolve() not in dest.parents:raise ValueError('Unsafe saved download target')
        dest.parent.mkdir(exist_ok=True)
        if 'figures' in dest.name:parts=[out/'figures']+list((out/'cell_types').glob('*/figures'))
        elif 'tables' in dest.name:parts=[out/'tables']+list((out/'cell_types').glob('*/tables'))
        elif dest.stem.startswith('cell_type_'):
            types=sorted((out/'cell_types').glob('*'));i=int(dest.stem.rsplit('_',1)[1])-1;parts=[types[i]]
        else:parts=[out]
        with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
            for part in parts:
                for p in part.rglob('*'):
                    if p.is_file() and p.suffix!='.zip':z.write(p,p.relative_to(out))


def attach(out,fragment):
    p=Path(out)/'report.html';text=p.read_text();pos=text.find('<h2')
    text=text[:pos]+fragment+text[pos:] if pos>=0 else text.replace('</html>',fragment+'</html>')
    p.write_text(text)


def scope_table(scope):
    labels={'samples':'Patients','patients':'Patients','cells':'Cells','cell_types':'Cell types','callers':'Callers','references':'Reference sets'}
    rows=[]
    for key,value in scope.items():
        if value==[]:continue
        rows.append({'Selection':labels.get(key,key),'Value':', '.join(value) if value is not None else 'All cells within selected patients'})
    return table(rows,['Selection','Value'])


def replot(out,rscript='Rscript'):
    """Invoke the frozen drivers exclusively on their saved plotting tables."""
    out=Path(out).resolve();code=Path(__file__).parent/'plotting';kind=level(out)
    roots=list((out/'cell_types').iterdir()) if kind=='celltype' else [out]
    for root in roots:
        driver='smartseq_driver.R' if kind=='smartseq' else 'pipeline_driver.R'
        (root/'provenance').mkdir(exist_ok=True)
        with (root/'provenance/release_replot.log').open('w') as log:
            subprocess.run([rscript,'--vanilla',str(code/driver),str(code/'fixed_plots.R'),str(root)],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=300)
    # Frozen HTML embeds the same existing fixed-driver images. Verify equality;
    # never let HTML silently show a different drawing from the exported PNG.
    return {'roots':len(roots),'driver':driver}


def export(run,out,*,rscript='Rscript',replot_figures=False,llm_summary=False,selection=None):
    run=Path(run).resolve();out=copy_saved(run,out)
    from .summary_layout import strip_summary
    report=out/'report.html';report.write_text(strip_summary(report.read_text()))
    before={str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*.png')}
    if replot_figures:
        replot(out,rscript)
        after={str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*.png')}
        if before!=after:raise ValueError('Saved and regenerated PNGs differ; report withheld for review')
    status={'base_report':'complete','level':level(run),'source_run':str(run),'source_sha256':hashlib.sha256((run/'benchmark/results.json').read_bytes()).hexdigest(),'summary':'disabled','replot':replot_figures}
    if llm_summary or selection:
        try:
            from .summary import generate,render_selection
            if selection is None:selection=generate(run,out/'provenance/model_summary')
            fragment=render_selection(selection,out)
            from .summary_layout import apply
            apply(out,selection,fragment);status['summary']='complete'
        except Exception as exc:
            status['summary']='not_generated';status['error_type']=type(exc).__name__
            report.write_text(report.read_text().replace('</html>','<details><summary>Optional result summary</summary><p>The optional model summary was not generated. The complete base report remains available.</p></details></html>'))
    (out/'provenance/delivery_status.json').write_text(json.dumps(status,indent=2))
    archives(out)
    return status
