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
_STRATEGIES = {'generic', 'source', 'pytest-failures', 'test-success', 'compiler', 'structured', 'plain-small', 'differential', 'diagnostic-raw'}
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


def usage_report(store: Store, *, session_paths=(), baseline_paths=(),
                 session_id=None, epoch=None) -> dict:
    """Read the existing private ledger; do not read raw artifacts or send data."""
    if baseline_paths and not session_paths:
        raise ValueError('Supply --session when using --baseline-session')
    if session_id is not None:
        from .evidence import validate_scope
        validate_scope(session_id, epoch or 'all', [])
    elif epoch is not None:
        raise ValueError('epoch requires session_id')
    total = _bucket()
    source = _bucket()
    source_refs = set()
    context_ops = defaultdict(_bucket)
    operations = defaultdict(int)
    origins = defaultdict(int)
    profiles = defaultdict(int)
    automatic_baselines = 0
    token_counts = defaultdict(lambda: {'measured_events':0,'emitted_tokens':0,'original_measured_events':0,'original_tokens':0})
    deduplicated = 0
    commands, strategies = defaultdict(_bucket), defaultdict(_bucket)
    owners = defaultdict(set)
    recoveries = []
    coverage = dict(events=0, excluded_session_events=0, unscoped_events=0, unreadable_events=0, unpaired_captures=0,
                    incomplete_captures=0, unknown_capture_completeness=0,
                    unknown_command_captures=0, unknown_strategy_captures=0,
                    recovery_without_byte_count=0, other_events=0,
                    other_emitted_bytes=0, unpaired_capture_emitted_bytes=0)
    warnings = []
    from .ledger import iter_events
    for _,event in iter_events(store):
        if event is None:
            coverage['unreadable_events'] += 1
            continue
        if not event.get('session_id'):
            coverage['unscoped_events'] += 1
        if session_id is not None and (event.get('session_id') != session_id or
                                       epoch is not None and event.get('epoch') != epoch):
            coverage['excluded_session_events'] += 1
            continue
        coverage['events'] += 1
        operation = event.get('operation')
        if isinstance(operation, str) and len(operation) <= 64:
            operations[operation] += 1
        deduplicated += event.get('evidence_deduplicated') is True
        automatic_baselines += event.get('automatic_baseline') is True
        origin=event.get('origin')
        origins[origin if origin in ('runner','cli','mcp','claude_hook') else 'unknown']+=1
        profile=event.get('profile')
        profiles[profile if profile in ('conservative','balanced','aggressive') else 'unknown']+=1
        measurement = event.get('token_measurement')
        if isinstance(measurement, dict) and measurement.get('method') in (
                'exact o200k_base BPE','exact cl100k_base BPE','estimate: ceil(UTF-8 bytes / 4)'):
            measured = _count(measurement.get('tokens'))
            if measured is not None:
                bucket = token_counts[measurement['method']]
                bucket['measured_events'] += 1
                bucket['emitted_tokens'] += measured
                original_count = _count(measurement.get('original_tokens'))
                if original_count is not None:
                    bucket['original_measured_events'] += 1
                    bucket['original_tokens'] += original_count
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
        elif isinstance(operation, str) and operation.startswith('context_') and _count(event.get('baseline_view_bytes')) is not None and emitted is not None:
            base = event['baseline_view_bytes']
            for bucket in (source, context_ops[operation]):
                bucket['captures'] += 1
                bucket['original_bytes'] += base
                bucket['emitted_bytes'] += emitted
                bucket['expanded_captures'] += emitted > base
            source_refs.update(_refs(event))
        elif isinstance(operation, str) and operation in _RECOVERIES:
            recoveries.append((_refs(event), emitted))
        else:
            coverage['other_events'] += 1
            coverage['other_emitted_bytes'] += emitted or 0
    unattributed = {key: {'calls': 0, 'bytes': 0} for key in ('command', 'strategy')}
    for refs, emitted in recoveries:
        # Only a uniquely source-owned artifact is charged to source recovery.
        # Unknown or mixed ownership stays in the original global capture bucket.
        if refs & source_refs and not any(ref in owners for ref in refs):
            source['recovery_calls'] += 1
            if emitted is None:
                coverage['recovery_without_byte_count'] += 1
            else:
                source['recovery_bytes'] += emitted
            continue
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
        'session_filter': {'session_id':session_id,'epoch':epoch},
        'operations': dict(sorted(operations.items())),
        'deduplicated_events': deduplicated,
        'automatic_baseline_events':automatic_baselines,
        'by_origin':dict(sorted(origins.items())),
        'by_profile':dict(sorted(profiles.items())),
        'source_context': {'measurement':'Compared with the ordinary returned source view, not full native source reads; per-operation values exclude unattributed recovery.',
                           'total': _finish(source), 'by_operation': {k:_finish(v) for k,v in sorted(context_ops.items())}},
        'token_measurements_by_method': dict(sorted(token_counts.items())),
        'by_command': {key: _finish(commands[key]) for key in sorted(commands)},
        'by_strategy': {key: _finish(strategies[key]) for key in sorted(strategies)},
        'unattributed_recovery': unattributed,
        'coverage': coverage,
        'warnings': warnings,
    }
    if session_id is not None:
        report['scope'] = 'Only ledger events explicitly labeled with this session/epoch. Untagged or other sessions are excluded; provider logs are a separate measurement.'
    if session_paths:
        from .audit import audit_paths, compare_reports
        report['observed_session_usage'] = audit_paths(list(session_paths))
        if baseline_paths:
            baseline = audit_paths(list(baseline_paths))
            report['baseline_session_usage'] = baseline
            report['session_comparison'] = compare_reports(baseline, report['observed_session_usage'])
    return report
