"""Conservative command-aware terminal diagnostic adapters.

Recognize literal displayed evidence; never infer test counts from a log.
Unknown reporters and commands are handled by the existing generic fallback.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import PureWindowsPath
import re
import shlex

from .diagnostic_types import Diagnostic, DiagnosticReport

_ANSI = re.compile(r'\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))')
_PLAYWRIGHT = re.compile(r'^\s*\d+\)\s+(\[[^\]]+\]\s+›\s+.+)$')
_JS_SUITE = re.compile(r'^\s*FAIL\s+(.+\.(?:[cm]?[jt]sx?)(?:\s+.*)?)$')
_JS_TEST = re.compile(r'^\s*●\s+(.+)$')
_CARGO = re.compile(r'^---- (.+) (?:stdout|stderr) ----$')
_GO = re.compile(r'^\s*--- FAIL: (.+?)(?: \([\d.]+s\))?\s*$')
_RUFF = re.compile(r'^(?:.+:\d+:\d+:\s+)?[A-Z][A-Z0-9]{0,7}\d{3,4}\s+\S.+$')
_ESLINT = re.compile(r'^\s+\d+:\d+\s+(error|warning)\s+\S', re.I)
_ESLINT_COMPACT = re.compile(r'^.+: line \d+, col \d+, (Error|Warning) - .+$')
_FILE = re.compile(r'^\S.*\.(?:[cm]?[jt]sx?|vue|svelte|json|html|css|py)(?:\s*)$')
_LOG = re.compile(r'^(?:(?:\d{4}-\d\d-\d\d[T ][^\s]+|[A-Z][a-z]{2}\s+\d{1,2}\s+\d\d:\d\d:\d\d)\s+)?(?:[^:\s]+(?:\[\d+\])?:\s+)?\[?(?:ERROR|FATAL|CRITICAL|PANIC)\]?(?:[\s:]|$)', re.I)
_GIT = re.compile(r'^(?:remote:\s+)?(?:fatal|error):\s+\S', re.I)
_CI = re.compile(r'^(?:.*?\s)?(?:##\[error\]|::error(?:\s+[^:]*)?::)\s*\S', re.I)


def _family(metadata):
    meta = metadata or {}
    argv = meta.get('argv')
    if not argv and isinstance(meta.get('command'), str):
        try:
            argv = shlex.split(meta['command'])
        except ValueError:
            return ''
    if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(x, str) for x in argv):
        return ''
    name = PureWindowsPath(argv[0]).name.lower().removesuffix('.exe').removesuffix('.cmd')
    args = list(argv[1:])
    if name in ('npm', 'pnpm', 'yarn', 'npx'):
        while args and args[0] in ('run', 'exec', '--', '--yes', '-y'):
            args.pop(0)
        if args and args[0] in ('jest', 'vitest', 'playwright', 'test'):
            return 'js'
        if args and args[0] in ('eslint', 'lint'):
            return 'eslint'
        if args and args[0] == 'ruff':
            return 'ruff'
    if name in ('jest', 'vitest', 'playwright'):
        return 'js'
    if name in ('eslint', 'ruff'):
        return name
    if name == 'cargo' and args[:1] == ['test']:
        return 'cargo'
    if name == 'go' and args[:1] == ['test']:
        return 'go'
    if name == 'git' and args and args[0] not in ('diff', 'show', 'grep', 'log'):
        return 'git'
    if name == 'gh' and args[:2] == ['run', 'view'] and '--log-failed' in args:
        return 'ci'
    if name == 'docker' and (args[:1] == ['logs'] or args[:2] == ['compose', 'logs']):
        return 'logs'
    if name == 'journalctl' or (name == 'tail' and any(a.endswith('.log') for a in args)):
        return 'logs'
    return ''


def _log_error(line):
    if _LOG.match(line):
        return True
    if line.startswith('{') and len(line) <= 65536:
        try:
            obj = json.loads(line)
        except (ValueError, RecursionError):
            return False
        if isinstance(obj, dict):
            level = obj.get('level', obj.get('severity'))
            return isinstance(level, str) and level.casefold() in {'error', 'fatal', 'critical', 'panic'}
    return False


def parse_structured(text: str, metadata: dict | None = None) -> DiagnosticReport | None:
    family = _family(metadata)
    if not family:
        return None
    raw = text.splitlines(keepends=True)
    clean = [_ANSI.sub('', line).rstrip('\r\n') for line in raw]
    # (line number, literal label, status, phase, optional preceding filename).
    marks = []
    current_file = ''
    if family == 'js':
        # Prefer individual named failures over suite headings when a suite
        # includes them. Keep a suite-only record if it has no named failures.
        suite = None
        children = False
        for i, line in enumerate(clean):
            if match := _PLAYWRIGHT.match(line):
                if suite and not children:
                    marks.append(suite)
                suite, children = None, False
                marks.append((i, match[1], 'FAILED', 'call', ''))
            elif match := _JS_SUITE.match(line):
                if suite and not children:
                    marks.append(suite)
                suite, children = (i, match[1], 'FAILED', 'call', ''), False
            elif match := _JS_TEST.match(line):
                # Jest uses this marker for both failures and informational
                # bullets; require a recognized FAIL suite above it.
                if suite:
                    children = True
                    marks.append((i, suite[1] + ' :: ' + match[1], 'FAILED', 'call', raw[suite[0]]))
        if suite and not children:
            marks.append(suite)
    else:
        for i, line in enumerate(clean):
            match = None
            if family == 'cargo':
                match = _CARGO.match(line)
            elif family == 'go':
                match = _GO.match(line)
            if match:
                marks.append((i, match[1], 'FAILED', 'call', ''))
            elif family == 'ruff' and _RUFF.match(line):
                marks.append((i, line, 'ERROR', 'lint', ''))
            elif family == 'eslint':
                if _FILE.match(line):
                    current_file = raw[i]
                elif match := _ESLINT.match(line):
                    marks.append((i, current_file.strip() + ': ' + line.strip(), match[1].upper(), 'lint', current_file))
                elif match := _ESLINT_COMPACT.match(line):
                    marks.append((i, line, match[1].upper(), 'lint', ''))
            elif ((family == 'logs' and _log_error(line))
                  or (family == 'git' and _GIT.match(line))
                  or (family == 'ci' and (_CI.match(line) or _GIT.match(line)))):
                marks.append((i, line, 'ERROR', 'log', ''))
    if not marks:
        return None
    marks.sort(key=lambda item: item[0])
    records = []
    tests = family in ('js', 'cargo', 'go')
    for n, (start, label, status, phase, prefix) in enumerate(marks):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(raw)
        # For log/lint formats retain complete recognized lines (with filename
        # context where needed); adjacent unclassified text stays in raw recall.
        # Ruff's multiline renderer includes source/caret evidence in its block.
        if not tests and family != 'ruff':
            end = start + 1
        block = prefix + ''.join(raw[start:end])
        signature = hashlib.sha256(block.encode('utf-8')).hexdigest() if not tests else None
        records.append(Diagnostic(
            id=f'{"F" if tests else "D"}{n + 1}', label=label, status=status,
            detail=block, traceback=block, phase=phase, signature=signature,
            start_line=start + 1, end_line=end))
    return DiagnosticReport(
        'structured', f'Recognized {family} diagnostic evidence: {len(records)} record(s).',
        tuple(records),
        notices=('Recognized terminal records only; reporter completeness is unverified. '
                 'Use raw recall for unclassified lines, surrounding logs, or custom reporter output.',),
        inventory_complete=None)
