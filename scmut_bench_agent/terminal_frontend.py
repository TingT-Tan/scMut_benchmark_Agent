"""Interactive shell presentation around the unchanged API client."""
import contextlib
import copy
import os
import sys
import threading
import time
from . import __version__
from .terminal_ui import TerminalUI, TraceStream, interactive_terminal, prompt_context

HELP = '''### Session commands
- `/help` — show this guide, without a model call.
- `/status` — read the actual background-job phases, without a model call.
- `/confirm PLAN_ID` — approve only the displayed immutable plan.
- `/quit` — exit; an already approved running job is allowed to finish.

Ask questions in English or Chinese. Omitted selections persist. Read-only queries
need no confirmation. New benchmark, plotting and report outputs require a plan.
Use `--verbose` for raw trace output, or `--plain` for a static text fallback.
'''


def terminal(args, create):
    plain = getattr(args, 'plain', False)
    with prompt_context(not plain and 'NO_COLOR' not in os.environ and interactive_terminal(sys.stdout)):
        client = create(args)
        ui = TerminalUI(plain=plain, verbose=getattr(args, 'verbose', False),
                        key=client.transport.key, log=client.session / 'terminal_trace.jsonl')
        if args.workspace:
            client.analysis.settings['_progress'] = ui.stage
        ui.startup(__version__, client.model,
                   'Workspace' if args.workspace else 'Saved results',
                   args.workspace or args.run, client.session)
        stream = TraceStream(ui, client)
        stop = threading.Event()
        seen = set()

        def job_snapshot():
            return copy.deepcopy(getattr(client.analysis, 'job', None))

        def notify():
            while not stop.wait(.3):
                job = job_snapshot()
                if job and job['status'] != 'running' and job['job_id'] not in seen:
                    seen.add(job['job_id'])
                    ui.job(job)

        observer = threading.Thread(target=notify, daemon=True)
        observer.start()
        interrupted = False
        try:
            while True:
                try:
                    text = ui.read()
                except EOFError:
                    break
                if text in ('/quit', '/exit'):
                    break
                if not text:
                    continue
                ui.record('user_input', text)
                if text == '/help':
                    ui.answer(HELP)
                    continue
                if text == '/status':
                    ui.job(job_snapshot())
                    continue
                if text.startswith('/confirm') and len(text.split(maxsplit=1)) != 2:
                    ui.notice('Use /confirm followed by the Plan ID shown in the review panel.', 'warning')
                    continue
                try:
                    ui.started = time.monotonic()
                    ui.phase = 'Thinking'
                    ui.notice('Thinking…', 'muted')
                    # Only legacy print output is captured. Prompts, tools, validation,
                    # approvals, messages and scientific result objects are unchanged.
                    with contextlib.redirect_stdout(stream):
                        result = client.confirm(text.split(maxsplit=1)[1]) if text.startswith('/confirm ') else client.ask(text)
                    ui.end_live()
                    ui.tools(client.calls)
                    ui.connection(getattr(client.transport, 'requests', []))
                    for call in result['tool_calls']:
                        plan = (call.get('result') or {}).get('plan')
                        if plan and call['success']:
                            active = getattr(client.analysis, 'delegate', client.analysis)
                            rows = getattr(active, 'data', {}).get('per_sample', [])
                            platforms = sorted({r['platform'] for r in rows if r.get('platform')})
                            ui.plan(plan, getattr(active, 'kind', 'Not recorded'), ', '.join(platforms) or 'Not recorded')
                    ui.answer(result['answer'])
                    ui.notice('Turn completed · %.2f s' % (time.monotonic() - ui.started), 'muted')
                    if result.get('completion') != 'await_confirmation':
                        job = job_snapshot()
                        ui.phase = ('RTG benchmarking' if ui.rtg else job.get('stage','Running')) if job and job['status'] == 'running' else 'Completed with warnings' if job and (job.get('overall')=='completed_with_warnings' or job.get('summary')=='unavailable') else 'Completed'
                except (ValueError, RuntimeError, OSError) as exc:
                    ui.end_live()
                    ui.tools(client.calls)
                    ui.phase = 'Failed'
                    ui.notice(ui.clean(exc), 'error')
                    ui.record('error', exc)
                finally:
                    ui.started = None
        except KeyboardInterrupt:
            interrupted = True
            raise
        finally:
            job = job_snapshot()
            if not interrupted and job and job['status'] == 'running':
                ui.notice('Waiting for the already-approved job to finish. No new work is started.', 'warning')
                while (job_snapshot() or {}).get('status') == 'running':
                    time.sleep(.3)
                job = job_snapshot()
            stop.set()
            observer.join(timeout=2)
            if job and job['job_id'] not in seen:
                ui.job(job)
            ui.end_live()
            client.save()
