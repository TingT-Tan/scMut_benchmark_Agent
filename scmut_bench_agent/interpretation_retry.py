"""Copy-on-write interpretation repair: no evaluator or plotting entry point."""
import json, shutil, time
from pathlib import Path
from .interpretation import scientific_hashes, generate, dump


def retry(report, out, model=None, timeout=100, progress=None):
    report, out = Path(report).resolve(), Path(out).absolute()
    required = ('report.html', 'scope_manifest.json', 'benchmark/results.json',
                'benchmark/config.json', 'pipeline_config.json')
    if out.exists() or report == out or report in out.parents:
        raise ValueError('Choose a new output directory outside the source report')
    for p in report.rglob('*'):
        if p.is_symlink():
            raise ValueError('Report repair does not follow symlinks')
    if any(not (report / p).is_file() for p in required):
        raise ValueError('A selected-result evidence report is required; missing manifest/config/results')
    before = scientific_hashes(report)
    # Read every retained image/table before allocating output; no original inputs needed.
    for name in before:
        if not (report / name).is_file():
            raise ValueError('Missing saved evidence: ' + name)
    shutil.copytree(report, out, ignore=shutil.ignore_patterns('*.zip', '*.tmp'))
    # Verify recorded original execution, without treating export-stage zero as benchmark zero.
    source_manifest = json.loads((report / 'scope_manifest.json').read_text())
    raw = Path(source_manifest.get('source_run', ''))
    summaries = list((raw / 'benchmark/backend').glob('*/rtg/summary.txt')) if raw.is_dir() else []
    lineage = out / 'provenance/benchmark_lineage.json'
    if not lineage.exists():
        dump(lineage, {'original_benchmark_rtg_tasks': len(summaries) if summaries else 'Unknown',
                       'evidence': [str(p) for p in summaries], 'report_generation_rtg_tasks': 0,
                       'interpretation_retry_rtg_tasks': 0})
    start = time.monotonic()
    try:
        status = generate(out, model=model, timeout=timeout, progress=progress)
        if scientific_hashes(report) != before or scientific_hashes(out) != before:
            raise ValueError('Scientific files changed; source report is retained')
        receipt = {'operation': 'interpretation_only_retry', 'source_report': str(report),
                   'rtg_tasks_executed': 0, 'r_plotting_tasks_executed': 0,
                   'scientific_sha256_before': before, 'scientific_sha256_after': scientific_hashes(out),
                   'seconds': time.monotonic() - start, 'interpretation': status}
        dump(out / 'provenance/interpretation_retry.json', receipt)
        from .report_view import archives
        archives(out)
        return receipt
    except Exception:
        # Output is independent. Never delete or alter the usable source report.
        raise
