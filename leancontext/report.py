"""Local usage reporting with explicit denominators and optional session audits."""
from __future__ import annotations

from collections import defaultdict
import json
from pathlib import PureWindowsPath
import re

from .store import Store

_COMMANDS = frozenset('python pytest py.test npm pnpm yarn npx cargo go git gh docker journalctl tail rg grep cat sed awk head make cmake ninja gcc g++ clang clang++ tsc node jest vitest ruff eslint playwright bash sh powershell pwsh cmd java mvn gradle dotnet'.split())
_SUBCOMMANDS = {
    'npm': {'test', 'build', 'lint', 'check', 'typecheck', 'install'},
    'pnpm': {'test', 'build', 'lint', 'check', 'typecheck', 'install'},
    'yarn': {'test', 'build', 'lint', 'check', 'typecheck', 'install'},
    'cargo': {'test', 'build', 'check', 'clippy', 'run'},
    'go': {'test', 'build', 'vet', 'run'},
    'git': {'status', 'log', 'diff', 'show', 'fetch', 'pull', 'push'},
    'docker': {'logs', 'build', 'ps', 'compose'},
    'gh': {'run', 'pr', 'issue'},
    'ruff': {'check', 'format'},
    'dotnet': {'test', 'build', 'restore'},
}
_COMMAND_LABELS = _COMMANDS | {'other', 'python -m pytest', 'python -m unittest'} | {
    f'{name} {verb}' for name, verbs in _SUBCOMMANDS.items() for verb in verbs
}
_STRATEGIES = {'generic', 'source', 'pytest-failures', 'test-success', 'compiler', 'structured', 'plain-small', 'differential'}
_CAPTURES = {'run', 'claude_hook'}
_RECOVERIES = {'recall', 'recall_many', 'diagnostics', 'diff_diagnostics'}
_REF_FIELDS = ('ref', 'result_ref', 'raw_hook_ref', 'stdout_ref', 'stderr_ref', 'diagnostic_ref', 'raw_ref')


def command_family(argv: list[str]) -> str:
    """Allowlisted labels only: never persist arbitrary arguments or paths."""
    if not argv or not isinstance(argv[0], str):
        return 'other'
    name = PureWindowsPath(argv[0]).name.lower().removesuffix('.exe')
    if re.fullmatch(r'python(?:3(?:\.\d+)?)?', name):
        name = 'python'
    if name not in _COMMANDS:
        return 'other'
    args = argv[1:]
    if name == 'python' and args[:2] in (['-m', 'pytest'], ['-m', 'unittest']):
        return f'python -m {args[1]}'
    if name in ('npm', 'pnpm', 'yarn') and args[:1] == ['run']:
        args = args[1:]
    if args and isinstance(args[0], str) and args[0] in _SUBCOMMANDS.get(name, ()):
        return f'{name} {args[0]}'
    return name


def _count(value):
    return value if type(value) is int and 0 <= value <= 10**15 else None


def _label(value, allowed):
    return value if isinstance(value, str) and value in allowed else 'unknown'


def _refs(event):
    values = [event.get(field) for field in _REF_FIELDS]
    extra = event.get('artifact_refs')
    if isinstance(extra, list):
        values.extend(extra)
    return {v for v in values if isinstance(v, str) and re.fullmatch(r'[0-9a-f]{24}', v)}


def _bucket():
    return dict(captures=0, original_bytes=0, emitted_bytes=0, expanded_captures=0,
                recovery_calls=0, recovery_bytes=0)


def _finish(bucket):
    original, emitted, recovery = (bucket[k] for k in ('original_bytes', 'emitted_bytes', 'recovery_bytes'))
    gross = original - emitted
    net = gross - recovery
    return {**bucket, 'gross_bytes_avoided': gross, 'net_bytes_avoided': net,
            'estimated_net_tokens_avoided': net / 4,
            'net_reduction_pct': round(100 * net / original, 2) if original else None}


def usage_report(store: Store, *, session_paths=(), baseline_paths=()) -> dict:
    """Read the existing private ledger; do not read raw artifacts or send data."""
    if baseline_paths and not session_paths:
        raise ValueError('Supply --session when using --baseline-session')
    total = _bucket()
    commands, strategies = defaultdict(_bucket), defaultdict(_bucket)
    owners = defaultdict(set)
    recoveries = []
    coverage = dict(events=0, unreadable_events=0, unpaired_captures=0,
                    incomplete_captures=0, unknown_capture_completeness=0,
                    unknown_command_captures=0, unknown_strategy_captures=0,
                    recovery_without_byte_count=0, other_events=0,
                    other_emitted_bytes=0, unpaired_capture_emitted_bytes=0)
    warnings = []
    for path in sorted((store.base / 'events').glob('*.json')):
        if path.is_symlink():
            coverage['unreadable_events'] += 1
            continue
        try:
            event = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(event, dict):
                raise ValueError('Event is not an object')
        except (OSError, ValueError, RecursionError):
            coverage['unreadable_events'] += 1
            continue
        coverage['events'] += 1
        operation = event.get('operation')
        original = _count(event.get('original_bytes'))
        emitted = _count(event.get('emitted_bytes'))
        if isinstance(operation, str) and operation in _CAPTURES:
            if original is None or emitted is None:
                coverage['unpaired_captures'] += 1
                coverage['unpaired_capture_emitted_bytes'] += emitted or 0
                continue
            command = _label(event.get('command_family'), _COMMAND_LABELS)
            strategy = _label(event.get('strategy'), _STRATEGIES)
            coverage['unknown_command_captures'] += command == 'unknown'
            coverage['unknown_strategy_captures'] += strategy == 'unknown'
            complete = event.get('capture_complete')
            coverage['incomplete_captures'] += complete is False
            coverage['unknown_capture_completeness'] += complete is not True and complete is not False
            for bucket in (total, commands[command], strategies[strategy]):
                bucket['captures'] += 1
                bucket['original_bytes'] += original
                bucket['emitted_bytes'] += emitted
                bucket['expanded_captures'] += emitted > original
            for ref in _refs(event):
                owners[ref].add((command, strategy))
        elif isinstance(operation, str) and operation in _RECOVERIES:
            recoveries.append((_refs(event), emitted))
        else:
            coverage['other_events'] += 1
            coverage['other_emitted_bytes'] += emitted or 0
    unattributed = {key: {'calls': 0, 'bytes': 0} for key in ('command', 'strategy')}
    for refs, emitted in recoveries:
        total['recovery_calls'] += 1
        if emitted is None:
            coverage['recovery_without_byte_count'] += 1
            continue
        total['recovery_bytes'] += emitted
        candidates = {owner for ref in refs for owner in owners.get(ref, ())}
        for index, (key, groups) in enumerate((('command', commands), ('strategy', strategies))):
            labels = {owner[index] for owner in candidates}
            if len(labels) == 1:
                bucket = groups[next(iter(labels))]
                bucket['recovery_calls'] += 1
                bucket['recovery_bytes'] += emitted
            else:
                unattributed[key]['calls'] += 1
                unattributed[key]['bytes'] += emitted
    if coverage['unreadable_events'] or coverage['unpaired_captures'] or coverage['recovery_without_byte_count']:
        warnings.append('Some ledger events could not be measured; totals cover known byte counts only.')
    if coverage['unknown_command_captures'] or coverage['unknown_strategy_captures']:
        warnings.append('Older ledger events lack command/strategy labels and remain unknown.')
    if coverage['incomplete_captures'] or coverage['unknown_capture_completeness']:
        warnings.append('Only received/captured bytes are compared; some captures may not contain complete process output.')
    if any(v['calls'] for v in unattributed.values()):
        warnings.append('Unattributed recovery is charged globally, not guessed into command or strategy groups.')
    report = {
        'format': 'leancontext-report-v1',
        'measurement': 'Observed local capture payload bytes, including recorded recall and diagnostics output; not total session usage.',
        'token_estimate': 'Signed net bytes divided by 4; heuristic, not a tokenizer, provider bill, or quota measurement.',
        'scope': 'All readable project ledger events. Direct/bypassed host commands, transport envelopes, agent instructions and context replay are not observed. Other output has no comparable baseline and is reported separately.',
        'total': _finish(total),
        'by_command': {key: _finish(commands[key]) for key in sorted(commands)},
        'by_strategy': {key: _finish(strategies[key]) for key in sorted(strategies)},
        'unattributed_recovery': unattributed,
        'coverage': coverage,
        'warnings': warnings,
    }
    if session_paths:
        from .audit import audit_paths, compare_reports
        report['observed_session_usage'] = audit_paths(list(session_paths))
        if baseline_paths:
            baseline = audit_paths(list(baseline_paths))
            report['baseline_session_usage'] = baseline
            report['session_comparison'] = compare_reports(baseline, report['observed_session_usage'])
    return report
