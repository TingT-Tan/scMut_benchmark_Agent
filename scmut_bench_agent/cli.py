"""Public command line: offline analysis or run-bound terminal questions."""

import argparse
import subprocess
import sys
from pathlib import Path
from .inputs import InputError


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="scmut",
        description="Biallelic SNV record-ALT benchmarking and saved-result queries.",
    )
    from . import __version__
    parser.add_argument("--version", action="version", version="scmut " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser(
        "run",
        help="Inspect inputs, benchmark, plot with fixed R functions and write static HTML.",
    )
    run.add_argument(
        "--config",
        required=True,
        help="Pipeline JSON; paths resolve relative to this file.",
    )
    run.add_argument("--llm-summary", action="store_true", help="Optionally export a separate model-summary report after the ordinary run.")
    run.add_argument("--summary-out", type=Path, help="Fresh directory for optional summary export.")
    report = sub.add_parser("report", help="Export a complete base report from saved results; never run RTG.")
    report.add_argument("--run", required=True, type=Path)
    report.add_argument("--out", required=True, type=Path)
    report.add_argument("--replot", action="store_true", help="Verify fixed R drawings against existing PNGs using saved tables.")
    report.add_argument("--rscript", default="Rscript")
    report.add_argument("--llm-summary", action="store_true", help="Optional authenticated model summary; failure preserves the base report.")
    interpretation = sub.add_parser('interpret', help='Retry API interpretations in a new report copy; no RTG, R or statistics rerun.')
    interpretation.add_argument('--report', required=True, type=Path)
    interpretation.add_argument('--out', required=True, type=Path)
    interpretation.add_argument('--api-env', type=Path)
    interpretation.add_argument('--base-url')
    interpretation.add_argument('--model')
    interpretation.add_argument('--timeout', type=int, default=100)
    interpretation.add_argument('--yes', action='store_true', help='Explicitly approve only this interpretation-only copy.')
    chat = sub.add_parser(
        "chat",
        help="Use a Codex comparison backend or an independent OpenAI-compatible tool agent.",
    )
    chat.add_argument(
        "--run",
        required=False,
        type=Path,
        help="Completed result directory containing tables/performance.tsv.",
    )
    chat.add_argument("--agent", action="store_true", help="Bounded analysis tools with explicit confirmation for new outputs.")
    chat.add_argument("--rscript", default="Rscript", help="Existing Rscript executable for approved fixed-function plots.")
    chat.add_argument('--backend', choices=['codex','api'], default='api')
    chat.add_argument('--workspace', type=Path, help='Authorized original-input workspace; independent API agent only.')
    chat.add_argument('--reference', type=Path, help='Read-only genome.fa, genome.fa.fai and genome.sdf directory; fallback SCMUT_REFERENCE.')
    chat.add_argument('--settings', type=Path, help='Workspace execution settings, without credentials.')
    chat.add_argument('--base-url', help='OpenAI-compatible base URL, e.g. https://provider/v1; key stays in SCMUT_API_KEY.')
    chat.add_argument('--model')
    chat.add_argument('--api-env', type=Path, help='Private dotenv file; loaded in this process only, never copied or logged.')
    chat.add_argument('--reasoning-effort', choices=['low','medium','high'])
    chat.add_argument('--session-dir', type=Path)
    chat.add_argument('--sif', type=Path, help='Optional existing SIF for saved-result fixed R plotting; no model credentials mounted.')
    chat.add_argument('--plain', action='store_true', help='Static text fallback; no Rich or live terminal rendering (API backend).')
    chat.add_argument('--verbose', '--debug', action='store_true', help='Display raw model/tool trace in addition to the full session logs (API backend).')
    args = parser.parse_args(argv)
    if args.command=='chat' and (bool(args.run)==bool(args.workspace)):
        parser.error('Choose exactly one of --run or --workspace')
    if args.command=='chat' and args.backend=='codex' and args.workspace:
        parser.error('Codex comparison backend remains run-bound; use --backend api for workspace execution')
    try:
        if args.command == "run":
            from .pipeline import main as run_pipeline

            run_pipeline(["--config", args.config])
            if args.llm_summary:
                import json,uuid
                from .saved_report import export
                config=Path(args.config).resolve();spec=json.loads(config.read_text());source=(config.parent/spec['output']).resolve()
                out=args.summary_out or source.with_name(source.name+'_summary_'+uuid.uuid4().hex[:8])
                print(export(source,out,llm_summary=True))
        elif args.command == 'report':
            from .saved_report import export
            print(export(args.run,args.out,rscript=args.rscript,replot_figures=args.replot,llm_summary=args.llm_summary))
        elif args.command == 'interpret':
            import os, json
            from .api_agent import load_api_env, APITransport
            if args.api_env: load_api_env(args.api_env)
            transport = APITransport(args.base_url, args.model)
            os.environ['SCMUT_API_BASE_URL'] = transport.base_url
            os.environ['SCMUT_API_MODEL'] = transport.model
            print('Interpretation-only copy:', args.report, '->', args.out)
            print('RTG tasks: 0; R plotting tasks: 0; existing tables and figures preserved.')
            if not args.yes and input('Confirm [yes/no]: ').strip().lower() != 'yes':
                return 0
            from .interpretation_retry import retry
            receipt = retry(args.report, args.out, transport.model, args.timeout,
                            lambda text: print('[stage] ' + text, flush=True))
            print(json.dumps(receipt['interpretation'], indent=2))
            print('[output]', args.out.resolve() / 'report.html')
            return 0 if receipt['interpretation']['status'] == 'complete' else 1
        else:
            if args.backend=='api':
                from .launch import prepare
                prepare(args)
                from .api_terminal import terminal
                terminal(args)
                return 0
            if args.agent:
                from .analysis_agent import terminal_analysis
                from .unified_agent import UnifiedClient
                terminal_analysis(args.run,args.rscript,UnifiedClient)
            else:
                from .chat import terminal_chat
                terminal_chat(args.run)
    except (InputError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    return 0
