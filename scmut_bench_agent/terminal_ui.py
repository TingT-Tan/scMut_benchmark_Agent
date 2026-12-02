"""Terminal presentation only: no tools, numerical calculations or model prompts.

Rich draws output; prompt_toolkit owns the input line and toolbar. Without a
safe interactive terminal, use static output and defer background notices while
input() is active. Raw Markdown and trace records are retained independently.
"""
import contextlib
import json
import os
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path

try:
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from rich.theme import Theme
    from rich.progress import Progress, TextColumn, BarColumn
except ImportError:
    Console = None

LABELS = {
    'inspect_scope': 'Inspecting result scope', 'select_scope': 'Updating selection',
    'query_results': 'Querying benchmark results', 'compare_results': 'Comparing results',
    'query_concordance': 'Reading caller concordance', 'discover_data': 'Discovering inputs',
    'check_inputs': 'Validating inputs', 'create_plan': 'Preparing execution plan',
    'propose_analysis': 'Preparing analysis plan', 'execute_plan': 'Executing approved plan',
    'propose_interpretation_retry': 'Preparing interpretation-only retry',
    'summary_facts': 'Reading scientific evidence', 'submit_summary': 'Validating summary',
    'open_results': 'Opening saved results', 'choose_random_samples': 'Selecting samples',
    'job_status': 'Reading job status',
}


def interactive_terminal(stream):
    return bool(sys.stdin.isatty() and stream.isatty() and os.environ.get('TERM') not in ('dumb', 'unknown', None, ''))


def prompt_context(enabled):
    """The proxy safely writes above prompt_toolkit's input instead of over it."""
    if enabled:
        try:
            from prompt_toolkit.patch_stdout import patch_stdout
            return patch_stdout(raw=True)
        except ImportError:
            pass
    return contextlib.nullcontext()


class TerminalUI:
    def __init__(self, stream=None, plain=False, verbose=False, key='', log=None):
        self.stream = stream or sys.stdout
        self.plain = plain or Console is None
        self.verbose = verbose
        self.key = key
        self.log = Path(log) if log else None
        self.lock = threading.RLock()
        self.input_active = False
        self.pending = deque()
        self.phase = 'Ready'
        self.rtg = None
        self.started = None
        self.connected = False
        self.job_started = None
        self.final_elapsed = None
        self.last_call = 0
        self.durations = {}
        self.live = None
        self.prompt_session = None
        self.console = None if self.plain else Console(
            file=self.stream, no_color='NO_COLOR' in os.environ,
            force_terminal=False if 'NO_COLOR' in os.environ or os.environ.get('TERM')=='dumb' else None,
            theme=Theme({'heading': 'bold cyan', 'agent': 'bold magenta',
                         'success': 'green', 'warning': 'yellow', 'error': 'red',
                         'muted': 'dim', 'markdown.h1': 'bold cyan',
                         'markdown.h2': 'bold cyan', 'markdown.h3': 'bold cyan'}))
        if not self.plain and 'NO_COLOR' not in os.environ and interactive_terminal(self.stream):
            try:
                from prompt_toolkit import PromptSession
                from prompt_toolkit.styles import Style
                self.prompt_session = PromptSession(
                    bottom_toolbar=self.toolbar, refresh_interval=.5,
                    style=Style.from_dict({'prompt': 'ansicyan bold', 'toolbar': 'noreverse',
                                           'stage': 'ansicyan', 'warning': 'ansiyellow',
                                           'success': 'ansigreen', 'error': 'ansired'}),
                    color_depth=None)
            except ImportError:
                pass

    def clean(self, value):
        text = str(value)
        return text.replace(self.key, '[REDACTED]') if self.key else text

    def record(self, kind, value):
        if self.log:
            with self.lock:
                with self.log.open('a', encoding='utf-8') as f:
                    f.write(json.dumps({'time': time.time(), 'kind': kind, 'text': self.clean(value)}, ensure_ascii=False) + '\n')

    def emit(self, item, style=None):
        with self.lock:
            if self.input_active and not self.prompt_session:
                self.pending.append((item, style))
                return
            if self.console:
                self.console.print(item, style=style, markup=False, highlight=False)
            else:
                print(self.clean(item), file=self.stream, flush=True)

    def notice(self, text, style='muted'):
        self.emit(self.clean(text), style)

    def startup(self, version, model, mode, location, session):
        rows = [('Backend', 'OpenAI-compatible API'), ('Model', model), ('Mode', mode),
                ('Location', location), ('API', 'Not verified — checked on the first response'),
                ('Commands', '/help  /status  /confirm PLAN_ID  /quit')]
        if self.console:
            grid = Table.grid(padding=(0, 2))
            grid.add_column(style='muted'); grid.add_column()
            for a, b in rows: grid.add_row(a, self.clean(b))
            self.emit(Panel(grid, title='scMut Agent · ' + version, title_align='left', border_style='cyan'))
        else:
            self.notice('scMut Agent · ' + version)
            for a, b in rows: self.notice(a + ': ' + self.clean(b))
        self.notice('Session: ' + str(session), 'muted')

    def connection(self, requests):
        if not self.connected and any(r.get('success') for r in requests):
            self.connected = True
            self.notice('✓ API connected · response verified', 'success')

    def answer(self, text):
        self.record('assistant_markdown', text)
        self.end_live()
        self.notice('\nscMut Agent', 'agent')
        self.emit(Markdown(self.clean(text)) if self.console else self.clean(text))

    def rows(self, title, values, style='cyan'):
        if self.console:
            grid = Table.grid(padding=(0, 2)); grid.add_column(style='muted'); grid.add_column(overflow='fold')
            for a, b in values: grid.add_row(str(a), self.clean(b))
            self.emit(Panel(grid, title=title, title_align='left', border_style=style))
        else:
            self.notice(title)
            for a, b in values: self.notice(str(a) + ': ' + self.clean(b))

    def plan(self, plan, mode='Unknown', platform='Not recorded'):
        self.end_live()
        summary = plan.get('summary') or {}
        scope = plan.get('scope') or {}
        if not isinstance(summary, dict): summary = {}
        if not isinstance(scope, dict): scope = {}
        def first(*names):
            return next((source[n] for source in (scope, summary) for n in names if source.get(n) is not None), None)
        def count(value):
            return str(len(value)) if isinstance(value, (list, tuple, set)) else str(value) if value is not None else 'Not recorded'
        def names(value):
            return ', '.join(map(str, value)) if isinstance(value, (list, tuple)) else str(value) if value is not None else 'Not recorded'
        refs = first('references', 'reference_sets')
        patients = first('patients', 'samples', 'patient_count')
        values = [('Patients', count(patients)), ('Selected patients', names(patients)),
                  ('Callers', count(first('callers'))), ('Selected callers', names(first('callers'))),
                  ('Reference sets', names(refs)), ('Platform', names(first('platform', 'platforms')) if first('platform', 'platforms') else platform),
                  ('Analysis level', names(first('level', 'analysis_level')) if first('level', 'analysis_level') else mode),
                  ('RTG tasks', str(first('RTG_tasks', 'rtg_tasks') if first('RTG_tasks', 'rtg_tasks') is not None else plan.get('rtg_tasks', 0))),
                  ('Output', plan.get('output', 'Not recorded')), ('Plan ID', plan['plan_id']),
                  ('Confirm', '/confirm ' + plan['plan_id'])]
        if plan.get('operations') == ['retry_interpretation']:
            values.insert(0, ('Scope policy', plan.get('report_scope', 'Entire saved report; no refiltering')))
            values = [('Chat ' + k.lower() if k in ('Patients','Selected patients','Callers','Selected callers','Reference sets') else k, val) for k, val in values]
        self.phase = 'Awaiting confirmation'
        self.rows('Awaiting confirmation', values, 'yellow')
        if plan.get('operations') == ['retry_interpretation']:
            self.notice('Entire saved report retained · RTG 0 · R plotting 0', 'warning')
        self.record('plan', json.dumps(plan, ensure_ascii=False))

    def tools(self, calls):
        for index, call in enumerate(calls):
            if index < self.last_call: continue
            name = call['tool']; success = call['success']; result = call.get('result') or {}
            if name != 'finish':
                self.record('tool_event', json.dumps(call, ensure_ascii=False))
                if self.verbose:
                    self.notice(json.dumps(call, ensure_ascii=False, indent=2), 'muted')
            if name == 'finish' and success: continue
            label = LABELS.get(name, name)
            if name == 'compare_results': label = 'Comparing ' + str((call.get('arguments') or {}).get('dimension', 'results'))
            seconds = self.durations.get(index)
            duration = ' · %.2f s' % seconds if seconds is not None else ''
            warning = result.get('status') in ('completed_with_warnings', 'needs_clarification')
            self.notice(('✓ ' if success and not warning else '⚠ ' if warning else '✗ ') + label + duration,
                        'warning' if warning else 'success' if success else 'error')
            if not success:
                self.notice(self.clean(result.get('error', 'Tool rejected the request')), 'error')
                if result.get('diagnostics'): self.notice('Diagnostics: ' + self.clean(result['diagnostics']), 'warning')
                if result.get('legal_argument_schema'):
                    schema = result['legal_argument_schema']
                    props = schema.get('properties', schema)
                    hints = [key + ': ' + ', '.join(map(str, rule['enum'])) for key, rule in props.items() if isinstance(rule, dict) and 'enum' in rule]
                    self.notice('Legal arguments: ' + ('; '.join(hints) if hints else ', '.join(props)), 'warning')
        self.last_call = len(calls)

    def toolbar(self):
        seconds = time.monotonic() - self.started if self.started else time.monotonic() - self.job_started if self.job_started else self.final_elapsed
        elapsed = ' · %.1f s' % seconds if seconds is not None else ''
        text = self.phase
        if self.rtg:
            n, total = self.rtg
            width = max(4, min(22, (self.console.width if self.console else 80) // 4))
            filled = int(width * n / total) if total else 0
            text += '  ' + '━' * filled + '─' * (width - filled) + '  ' + str(n) + '/' + str(total)
        style = 'warning' if 'warning' in self.phase.lower() or 'confirmation' in self.phase else 'error' if 'failed' in self.phase.lower() else 'success' if 'completed' in self.phase.lower() else 'stage'
        return [('class:' + style, ' ' + text + elapsed + ' ')]

    def stage(self, text):
        self.record('stage', text)
        match = re.search(r'RTG completed (\d+)/(\d+)', text)
        with self.lock:
            if text == 'Running benchmark computation':
                self.job_started = time.monotonic(); self.final_elapsed = None
            self.phase = 'RTG benchmarking' if match else self.clean(text)
            self.rtg = tuple(map(int, match.groups())) if match else None
            if self.input_active and self.prompt_session:
                self.prompt_session.app.invalidate()
                return
            if match and self.console and self.console.is_terminal and self.prompt_session and 'NO_COLOR' not in os.environ:
                if self.live is None:
                    self.live = Progress(TextColumn('RTG benchmarking'), BarColumn(), TextColumn('{task.completed:.0f}/{task.total:.0f}'), console=self.console, auto_refresh=False, transient=True, redirect_stdout=False, redirect_stderr=False)
                    self.task = self.live.add_task('RTG', total=self.rtg[1]); self.live.start()
                self.live.update(self.task, completed=self.rtg[0]); self.live.refresh()
                return
            self.end_live()
            self.notice('[stage] ' + self.clean(text), 'heading')

    def end_live(self):
        with self.lock:
            if self.live is not None:
                self.live.stop(); self.live = None

    def read(self):
        with self.lock:
            self.end_live()
            self.input_active = True
        try:
            if self.prompt_session:
                from prompt_toolkit.formatted_text import FormattedText
                return self.prompt_session.prompt(FormattedText([('class:prompt', 'You> ')])).strip()
            return input('You> ').strip()
        finally:
            self.input_active = False
            with self.lock:
                while self.pending:
                    item, style = self.pending.popleft(); self.emit(item, style)

    def job(self, job):
        if not job:
            self.notice('No background job in this session. Saved-result queries remain available.'); return
        self.end_live()
        phases = job.get('phases', {})
        warning = job.get('overall') == 'completed_with_warnings' or job.get('summary') == 'unavailable' or 'failed' in phases.values()
        failed = job.get('status') == 'failed'
        title = 'Failed' if failed else 'Completed with warnings' if warning else 'Completed' if job.get('status') == 'complete' else 'Running'
        self.phase = title
        if job.get('status') != 'running':
            self.final_elapsed = job.get('elapsed_seconds'); self.job_started = None
        values = [('Stage', job.get('stage', 'Unknown')), ('Elapsed', '%.1f s' % job['elapsed_seconds'] if job.get('elapsed_seconds') is not None else 'Not recorded')]
        values += [(k.replace('_', ' ').title(), v) for k, v in phases.items()]
        report = job.get('report')
        if report and Path(report).is_file():
            root = Path(report).parent
            values += [('Figures', str(sum(1 for _ in root.rglob('*.png'))) + ' PNG · ' + str(sum(1 for _ in root.rglob('*.pdf'))) + ' PDF'), ('Report', report)]
        self.rows(title, values, 'red' if failed else 'yellow' if warning else 'green' if title == 'Completed' else 'cyan')
        for key in ('error', 'interpretation_error'):
            if job.get(key): self.notice(self.clean(job[key]), 'error')
        if warning and not failed:
            message = 'Scientific outputs are retained. Use an interpretation-only retry for failed AI panels.' if phases.get('interpretation')=='failed' or job.get('summary')=='unavailable' else 'One or more phases did not complete; review the phase status and errors above.'
            self.notice(message, 'warning')
        self.record('job_status', json.dumps(job, ensure_ascii=False))


class TraceStream:
    """Capture unchanged engine trace output; never redirect stdin or tool results."""
    def __init__(self, ui, client):
        self.ui, self.client = ui, client
        self.buffers = {}
        self.lock = threading.RLock()

    def write(self, value):
        with self.lock:
            key = threading.get_ident()
            text = self.buffers.get(key, '') + value
            while '\n' in text:
                line, text = text.split('\n', 1)
                self.ui.record('raw_trace', line)
                if self.ui.verbose:
                    self.ui.notice(line, 'muted')
                elif line and not line.startswith(('[model]', '[tool]')):
                    self.ui.notice(line, 'error' if re.search(r'error|failed', line, re.I) else 'warning' if re.search(r'warn', line, re.I) else 'muted')
                match = re.match(r'\[tool\] (\w+) finished in ([\d.]+) s', line)
                if match: self.ui.durations[len(self.client.calls)] = float(match[2])
                if line.startswith('[model] Request'):
                    self.ui.tools(self.client.calls)
                    self.ui.phase = 'Thinking'
                elif line.startswith('[tool] '): self.ui.phase = 'Using tools'
                self.ui.connection(getattr(self.client.transport, 'requests', []))
            self.buffers[key] = text
        return len(value)

    def flush(self):
        pass
