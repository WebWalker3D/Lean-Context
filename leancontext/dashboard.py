"""Readable local dashboard; never equates local payload bytes with provider quota."""
from __future__ import annotations

from .policy import effective
from .report import usage_report
from .storage import storage_status


def dashboard(store, *, session_id=None, epoch=None, session_paths=(), baseline_paths=()):
    return {'profile':effective(store.root)['profile'],
            'report':usage_report(store,session_id=session_id,epoch=epoch,
                                  session_paths=session_paths,baseline_paths=baseline_paths),
            'storage':storage_status(store)}


def _number(value):
    return 'unknown' if value is None else f'{value:,}'


def _pct(value):
    return 'n/a' if value is None else f'{value:+.2f}%'


def render_dashboard(data):
    report=data['report']
    capture=report['total']
    source=report['source_context']['total']
    storage=data['storage']
    scope=report['session_filter']
    lines=[
        f'LeanContext | {data["profile"]} profile',
        f'Local ledger: {scope["session_id"] or "all sessions"} / epoch {scope["epoch"] or "all"}',
        '',
        'Command capture (received bytes, net of recorded retrieval)',
        f'  Commands captured:          {_number(capture["captures"])}',
        f'  Received bytes:             {_number(capture["original_bytes"])}',
        f'  Returned bytes:             {_number(capture["emitted_bytes"])}',
        f'  Recovery bytes / calls:     {_number(capture["recovery_bytes"])} / {_number(capture["recovery_calls"])}',
        f'  Net payload bytes avoided:  {_number(capture["net_bytes_avoided"])} ({_pct(capture["net_reduction_pct"])})',
        f'  Estimated tokens avoided:   {capture["estimated_net_tokens_avoided"]:+,.1f} (bytes / 4)',
        f'  Output expansions:          {_number(capture["expanded_captures"])}',
        '',
        'Source-view reuse (separate denominator; not full native file reads)',
        f'  Returned source views:      {_number(source["captures"])}',
        f'  Net source bytes avoided:   {_number(source["net_bytes_avoided"])} ({_pct(source["net_reduction_pct"])})',
        f'  Source recovery bytes:      {_number(source["recovery_bytes"])}',
        f'  Acknowledged repeat events: {_number(report["deduplicated_events"])}',
        f'  Automatic baseline events:  {_number(report["automatic_baseline_events"])}',
        '',
        'By command family             Runs       Net bytes   Reduction',
    ]
    for name,bucket in sorted(report['by_command'].items(),key=lambda kv:(-abs(kv[1]['net_bytes_avoided']),kv[0])):
        lines.append(f'  {name:25} {bucket["captures"]:5,d} {bucket["net_bytes_avoided"]:15,d} {_pct(bucket["net_reduction_pct"]):>11}')
    if not report['by_command']:
        lines.append('  No command captures recorded.')
    lines.extend(['','Observed local entry points (not host adoption coverage)'])
    for name,count in report['by_origin'].items():
        lines.append(f'  {name}: {count:,}')
    if not report['by_origin']:
        lines.append('  No local events recorded.')
    lines.extend(['','Storage',
                  f'  {storage["total_bytes"]/1048576:,.2f} MiB used / {storage["limit_bytes"]/1048576:,.0f} MiB advisory limit',
                  f'  Active managed sessions: {storage["active_sessions"]:,}'])
    for name,bucket in storage['categories'].items():
        if bucket['files']:
            lines.append(f'  {name}: {bucket["files"]:,} files; {bucket["bytes"]/1048576:,.2f} MiB')
    if storage['over_limit']:
        lines.append('  WARNING: storage is over its advisory limit; review storage clean --to-limit.')
    if storage['active_sessions'] or storage['invalid_session_records']:
        lines.append('  Evidence deletion is fenced by active or invalid managed sessions.')
    if storage['maintenance_guard_present']:
        lines.append('  A maintenance/session transition guard is present.')
    lines.extend(['','Provider usage:'])
    if report.get('observed_session_usage') is None:
        lines.append('  Unknown; supply explicit session JSONL logs for observed counters.')
    else:
        for key,value in report['observed_session_usage']['totals'].items():
            lines.append(f'  {key}: {_number(value)}')
    if report.get('session_comparison'):
        lines.append('  See --json for the separate explicit baseline comparison.')
    for warning in report['warnings']:
        lines.append('  NOTE: '+warning)
    lines.append(f'  Unassigned local events: {report["coverage"]["unscoped_events"]:,}; '
                 f'other emitted bytes: {report["coverage"]["other_emitted_bytes"]:,}.')
    lines.append('Local estimates are not provider bills, quota, or whole-task savings. Bypassed host actions are unobserved.')
    return '\n'.join(lines)+'\n'
