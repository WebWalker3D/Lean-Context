"""Paged, source-exact symbol discovery with an optional content-addressed index.

The index contains bounded parser metadata, not source bodies. Every request
rediscovers eligible files and hashes current source before using cached
metadata. It is an accelerator/hint, never a stale authoritative source.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import time

from .repository import Repository, _Excluded, _lines, _matches_glob, MAX_SCAN_BYTES
from .store import Store, _private_dir, _atomic

_INDEX_VERSION = 1
_MAX_ROWS = 24000
_MAX_CACHE_BYTES = 8 * 1024 * 1024
_SYMBOL = re.compile(r'[A-Za-z_$][\w$]{0,127}\Z')
_WORD = re.compile(r'(?<![\w$])[A-Za-z_$][\w$]{0,127}(?![\w$])')
_DECL = re.compile(r'^\s*(?:(?:export|default|public|private|protected|static|async|pub)\s+)*(?:class|interface|struct|enum|trait|function|def|fn|func|const|let|var|type)\s+([A-Za-z_$][\w$]*)')
_IMPORT = re.compile(r'^\s*(?:import\b|from\b|use\b|#include\b|require\b)')
_TEST = re.compile(r'(?:^|/)(?:tests?|specs?)(?:/|$)|(?:^|/)(?:test_|[^/]+\.(?:test|spec)\.)|_test\.', re.I)


def _test_path(path):
    return bool(_TEST.search(path))


def _parse(text, suffix, *, target=None):
    """Return [name, kind, first, last, owner] rows. Heuristic != resolved call graph."""
    lines = _lines(text)
    rows = []
    limited = False

    def add(name, kind, first, last=None, owner=''):
        nonlocal limited
        if not isinstance(name, str) or not _SYMBOL.fullmatch(name):
            return
        if target is not None and name != target and kind != 'import':
            return
        if len(rows) >= _MAX_ROWS:
            limited = True
            return
        rows.append([name, kind, first, last or first, owner])

    method = 'lexical'
    if suffix == '.py':
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            tree = None
        if tree is not None:
            method = 'python-ast'
            class Visitor(ast.NodeVisitor):
                def __init__(self):
                    self.parents = []

                def definition(self, node):
                    start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                    add(node.name, 'definition', start, node.end_lineno, '.'.join(self.parents))
                    self.parents.append(node.name)
                    self.generic_visit(node)
                    self.parents.pop()

                visit_FunctionDef = definition
                visit_AsyncFunctionDef = definition
                visit_ClassDef = definition

                def visit_Call(self, node):
                    name = node.func.id if isinstance(node.func, ast.Name) else (
                        node.func.attr if isinstance(node.func, ast.Attribute) else None)
                    add(name, 'call', node.lineno, owner='.'.join(self.parents))
                    self.generic_visit(node)

                def visit_Name(self, node):
                    add(node.id, 'reference', node.lineno, owner='.'.join(self.parents))

                def visit_Attribute(self, node):
                    add(node.attr, 'reference', node.lineno, owner='.'.join(self.parents))
                    self.generic_visit(node)

                def visit_Import(self, node):
                    for alias in node.names:
                        add(alias.asname or alias.name.split('.')[0], 'import', node.lineno)

                def visit_ImportFrom(self, node):
                    for alias in node.names:
                        add(alias.asname or alias.name, 'import', node.lineno)
            try:
                Visitor().visit(tree)
            except (RecursionError, MemoryError):
                rows.clear()
                limited = False
                method = 'lexical'
    # Retain lexical references for comments/strings or unsupported syntax; do
    # not pretend they are symbol-resolved callers.
    if method == 'lexical':
        for number, line in enumerate(lines, 1):
            definition = _DECL.match(line)
            if definition:
                add(definition[1], 'definition-candidate', number)
            for match in _WORD.finditer(line):
                name = match[0]
                rest = line[match.end():].lstrip()
                kind = 'import' if _IMPORT.match(line) else 'call-candidate' if rest.startswith('(') else 'reference'
                add(name, kind, number)
                if limited and target is None:
                    break
            if limited and target is None:
                break
    return {'version': _INDEX_VERSION, 'method': method, 'rows': rows,
            'limited': limited}


def _valid_cache(obj, digest, suffix, line_count):
    if not isinstance(obj, dict) or obj.get('version') != _INDEX_VERSION or obj.get('sha256') != digest or obj.get('suffix') != suffix:
        return False
    rows = obj.get('rows')
    if (not isinstance(rows, list) or len(rows) > _MAX_ROWS or obj.get('limited') is not False
            or obj.get('method') not in ('python-ast', 'lexical')):
        return False
    return all(isinstance(row, list) and len(row) == 5 and isinstance(row[0], str)
               and _SYMBOL.fullmatch(row[0]) and row[1] in (
                   'definition', 'definition-candidate', 'call', 'call-candidate', 'reference', 'import')
               and type(row[2]) is int and type(row[3]) is int and 1 <= row[2] <= row[3] <= line_count
               and isinstance(row[4], str) for row in rows)


def _file_index(store, text, path, digest, *, indexed, target):
    suffix = PurePosixPath(path).suffix.lower()
    if not indexed:
        return _parse(text, suffix, target=target), False
    cache = store.base / 'symbol-index-v1'
    _private_dir(cache)
    key = hashlib.sha256(f'{_INDEX_VERSION}:{suffix}:{digest}'.encode()).hexdigest()
    file = cache / (key + '.json')
    if file.is_symlink():
        raise ValueError('Refusing symlink index record')
    try:
        if file.stat().st_size <= _MAX_CACHE_BYTES:
            saved = json.loads(file.read_text(encoding='utf-8'))
            if _valid_cache(saved, digest, suffix, len(_lines(text))):
                return saved, True
    except (OSError, ValueError, RecursionError):
        pass
    result = _parse(text, suffix)
    result.update(sha256=digest, suffix=suffix)
    if not result['limited']:
        data = json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        if len(data) <= _MAX_CACHE_BYTES:
            _atomic(file, data)
    elif target is not None:
        # A capped general index must not make a narrow query silently miss
        # occurrences past the cap. Reparse for the target with a fresh cap.
        result = _parse(text, suffix, target=target)
    return result, False


def inspect_symbols(store: Store, symbol: str | None = None, *, glob='*',
                    after=None, page_files=250, limit=30, max_chars=6000,
                    indexed=False, refresh_only=False):
    repo = Repository(store.root)
    glob = repo._glob(glob)
    if not refresh_only and (not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol)):
        raise ValueError('Use one literal identifier, not a regex or qualified expression')
    if type(page_files) is not int or not 1 <= page_files <= 1000:
        raise ValueError('page_files must be 1–1000')
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('limit must be 1–100')
    if type(max_chars) is not int or not 512 <= max_chars <= 12000:
        raise ValueError('max_chars must be 512–12000')
    if after is not None:
        after = repo._relative(after)
    inventory = repo.extended_inventory()
    # Never discover the tool's private cache even if explicitly configured
    # under the project root (the default cache is outside it).
    try:
        state_prefix = store.base.relative_to(repo.root).as_posix() + '/'
    except ValueError:
        state_prefix = None
    paths = [p for p in inventory.paths if (after is None or p > after)
             and _matches_glob(p, glob) and not (state_prefix and p.startswith(state_prefix))]
    deadline = time.monotonic() + 8
    scope = {'scanned': 0, 'bytes': 0, 'reused': 0, 'parsed': 0, 'excluded': {},
             'capped_files': 0, 'inventory_limited': inventory.limited,
             'inventory_reason': inventory.reason, 'source': inventory.source}
    candidates = []
    total = 0
    last = after
    processed = 0
    stop_reason = None

    def add(path, digest, lines, row, method):
        nonlocal total
        name, kind, start, end, owner = row
        if not (1 <= start <= end <= len(lines)):
            return
        # The current source line is always re-read, never reconstructed from
        # index metadata. Do not invent an occurrence from invalid cache data.
        if not any(m[0] == name for m in _WORD.finditer(lines[start-1])) and kind not in ('definition',):
            return
        is_test = _test_path(path)
        rank = {'definition': 0, 'definition-candidate': 1, 'call': 2,
                'call-candidate': 3, 'import': 4, 'reference': 6}.get(kind, 7)
        if is_test and kind != 'definition':
            rank = min(rank, 3)
        key = (rank, path, start, kind, name)
        # Keep bounded ranked candidates, while counting all observed matches.
        total += 1
        if len(candidates) >= limit and key >= candidates[-1][0]:
            return
        source = lines[start-1:end] if end-start < 40 else lines[start-1:start]
        excerpt = '\n'.join(f'{path}:{n}: {line}' for n, line in enumerate(source, start)) + '\n'
        entry = {'path': path, 'line': start, 'end_line': end, 'kind': kind,
                 'owner': owner, 'test_candidate': is_test, 'method': method, 'sha256': digest}
        candidates.append((key, entry, excerpt))
        candidates.sort(key=lambda item: item[0])
        if len(candidates) > limit:
            candidates.pop()

    for path in paths:
        if processed >= page_files:
            stop_reason = 'page file limit'
            break
        if time.monotonic() >= deadline:
            stop_reason = 'page time limit'
            break
        try:
            text, size, digest = repo._text(path, remaining=MAX_SCAN_BYTES-scope['bytes'])
        except FileNotFoundError:
            reason = 'missing'
        except _Excluded as exc:
            reason = exc.reason
            scope['bytes'] += exc.consumed
            if reason == 'scan_byte_limit':
                stop_reason = 'page byte limit'
                break
        else:
            scope['scanned'] += 1
            scope['bytes'] += size
            parsed, reused = _file_index(store, text, path, digest, indexed=indexed or refresh_only, target=symbol)
            scope['reused' if reused else 'parsed'] += 1
            scope['capped_files'] += bool(parsed['limited'])
            if not refresh_only:
                lines = _lines(text)
                rows = parsed['rows']
                hits = [row for row in rows if row[0] == symbol]
                # Avoid duplicate reference/call lines when a stronger
                # classification exists. Include imports near definitions.
                stronger = {row[2] for row in hits if row[1] != 'reference'}
                seen = set()
                for row in hits:
                    key = (row[1], row[2])
                    if key in seen or row[1] == 'reference' and row[2] in stronger:
                        continue
                    seen.add(key)
                    add(path, digest, lines, row, parsed['method'])
                if any(row[1].startswith('definition') for row in hits):
                    imports = [row for row in rows if row[1] == 'import' and row[0] != symbol]
                    for row in imports[:5]:
                        key = (row[1], row[2])
                        if key not in seen:
                            seen.add(key)
                            add(path, digest, lines, row, parsed['method'])
            reason = None
        if reason:
            scope['excluded'][reason] = scope['excluded'].get(reason, 0) + 1
        last = path
        processed += 1

    more = processed < len(paths)
    next_after = last if more and last != after else None
    scope.update(next_after=next_after, page_limited=more, page_reason=stop_reason,
                 complete=not more and not inventory.limited and not scope['capped_files'])
    header = ('[LeanContext incremental index refresh]\n' if refresh_only else
              f'[LeanContext inspect-symbol {symbol}; ranked exact source evidence]\n')
    footer = (f'\nScanned {scope["scanned"]} files / {scope["bytes"]} bytes; '
              f'parsed={scope["parsed"]}; index reused={scope["reused"]}; capped files={scope["capped_files"]}.\n'
              f'Inventory source={inventory.source}; inventory limited={inventory.limited}; '
              f'page limited={more}. ')
    if next_after:
        footer += f'Continue with --after {json.dumps(next_after, ensure_ascii=False)} (same glob/query).\n'
    elif more:
        footer += 'No cursor progress; narrow the glob and retry.\n'
    else:
        footer += 'End of discovered scope.\n'
    if inventory.limited:
        footer += 'Discovery itself was bounded; narrow the glob or project root; coverage is incomplete.\n'
    if not refresh_only:
        footer += ('Calls/imports and test associations are candidates, not resolved dependencies. '
                   'Re-read exact current source before editing.\n')
    parts = [header]
    matches = []
    used = len(header) + len(footer) + 160
    for _, entry, excerpt in candidates:
        note = (f'{entry["kind"]} {entry["path"]}:{entry["line"]}-{entry["end_line"]}'
                + (' [test candidate]' if entry['test_candidate'] else '') + '\n')
        if used + len(note) + len(excerpt) <= max_chars:
            parts.extend([note, excerpt])
            used += len(note) + len(excerpt)
            matches.append(entry)
        elif used + len(note) <= max_chars:
            parts.append(note)
            used += len(note)
            matches.append(entry)
    if not refresh_only:
        parts.append(f'{len(matches)} locations shown of {total} observed candidates; omitted locations may require a narrower glob or larger budget.\n')
    result = ''.join(parts) + footer
    # The continuation and scope notice must not be lost to a final renderer.
    if len(result) > max_chars:
        result = (header + footer)
        matches = []
    return {'text': result, 'budget_policy': 'source-continuation', 'scope': scope, 'matches': matches, 'candidate_count': total,
            'truncated': more or inventory.limited or len(matches) < total,
            'next_after': next_after}
