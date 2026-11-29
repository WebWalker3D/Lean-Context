"""Explicit evidence acknowledgement, scoped to a project/session/context epoch.

Receipts are immutable and content-addressed. They prove what the local tool
emitted, not what a provider retained. No acknowledgement means no suppression.
"""
from __future__ import annotations

import hashlib
import json
import re

from .store import Store

_REF = re.compile(r'[0-9a-f]{24}\Z')
_ID = re.compile(r'[A-Za-z0-9_.:-]{1,128}\Z')


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def validate_scope(session_id, epoch, known_refs):
    refs = [] if known_refs is None else known_refs
    if not isinstance(refs, (list, tuple)) or len(refs) > 32 or any(
            not isinstance(ref, str) or not _REF.fullmatch(ref) for ref in refs):
        raise ValueError('known_refs must contain at most 32 artifact references')
    if session_id is None and epoch is None and not refs:
        return None
    if not isinstance(session_id, str) or not _ID.fullmatch(session_id) or not isinstance(epoch, str) or not _ID.fullmatch(epoch):
        raise ValueError('Evidence requires bounded session_id and epoch; reset the epoch after context compaction')
    return (session_id, epoch, tuple(dict.fromkeys(refs)))


def _receipts(store, scope, kind):
    if not scope:
        return
    session, epoch, refs = scope
    for ref in refs:
        try:
            if store.info(ref).get('kind') != 'evidence-receipt':
                continue
            # Check size before decompression, then verify the stored hash.
            if store.info(ref).get('bytes', 1000000) > 16384:
                continue
            obj = json.loads(store.read(ref))
            if (isinstance(obj, dict) and obj.get('receipt_version') == 1
                    and obj.get('session') == session and obj.get('epoch') == epoch
                    and obj.get('kind') == kind and isinstance(obj.get('response_ref'), str)):
                # A pruned artifact cannot serve as recoverable evidence.
                store.info(obj['response_ref'])
                if store._path(obj['response_ref'], '.gz').is_file():
                    yield ref, obj
        except (ValueError, OSError, TypeError, KeyError, RecursionError):
            continue


def _issue(store, scope, kind, key, text, source=None):
    raw_ref = store.save(text, kind='evidence-response')
    obj = dict(receipt_version=1, session=scope[0], epoch=scope[1], kind=kind,
               fingerprint=key, response_ref=raw_ref, source=source)
    receipt = store.save(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')),
                         kind='evidence-receipt')
    return receipt, raw_ref


def run_evidence(store: Store, scope, key, text, *, status_text, max_chars):
    """Deduplicate only a newly executed, complete and exactly matching view."""
    if not scope:
        return text, None, None, False
    for ref, obj in _receipts(store, scope, 'run'):
        if obj.get('fingerprint') == key:
            result = (status_text + f'Exact repeated captured evidence; acknowledged receipt {ref}.\n'
                      f'Prior complete returned view: {obj["response_ref"]}; raw streams remain available.\n')
            if len(result) < len(text) and len(result) <= max_chars:
                return result, ref, obj['response_ref'], True
    # Reserve the receipt line without trimming any evidence. If it does not
    # fit, leave the original view alone.
    if len(text) + 150 > max_chars:
        return text, None, None, False
    receipt, raw_ref = _issue(store, scope, 'run', key, text)
    return text + f'\nEvidence receipt {receipt}; returned view {raw_ref}.\n', receipt, raw_ref, False


def context_evidence(store: Store, scope, op, result, rendered, *, max_chars):
    if not scope:
        return rendered, None, None, False
    key = fingerprint([op, rendered, result.get('sha256')])
    receipts = list(_receipts(store, scope, 'context'))
    for ref, obj in receipts:
        if obj.get('fingerprint') == key:
            text = (f'Exact repeated displayed {op} evidence; acknowledged receipt {ref}.\n'
                    f'Prior returned view: {obj["response_ref"]}. This is not proof of unchanged unobserved files.\n')
            if len(text) < len(rendered) and len(text) <= max_chars:
                return text, ref, obj['response_ref'], True
    source = None
    if op == 'read' and rendered == result.get('text') and result.get('end', 0) >= result.get('start', 1):
        source = {k: result[k] for k in ('path', 'sha256', 'start', 'end')}
        # Only full previous displayed ranges with identical file content may
        # suppress overlapping lines. Never infer knowledge from a file hash.
        intervals = []
        for ref, obj in receipts:
            prior = obj.get('source')
            if (isinstance(prior, dict) and prior.get('path') == source['path']
                    and prior.get('sha256') == source['sha256']
                    and type(prior.get('start')) is int and type(prior.get('end')) is int
                    and prior['end'] >= source['start'] and prior['start'] <= source['end']):
                intervals.append((prior['start'], prior['end'], ref))
        if intervals:
            lines = rendered.splitlines(keepends=True)
            # Repository.read uses exactly one physical line per selected source line.
            count = source['end'] - source['start'] + 1
            if len(lines) == count + 2:
                output = [lines[0]]
                omitted = 0
                run = None
                for i, line in enumerate(lines[1:1+count], source['start']):
                    match = next((ref for lo, hi, ref in intervals if lo <= i <= hi), None)
                    if match:
                        omitted += 1
                        if run and run[2] == match:
                            run = (run[0], i, match)
                        else:
                            if run:
                                output.append(f'[Lines {run[0]}–{run[1]} already acknowledged: {run[2]}]\n')
                            run = (i, i, match)
                    else:
                        if run:
                            output.append(f'[Lines {run[0]}–{run[1]} already acknowledged: {run[2]}]\n')
                            run = None
                        output.append(line)
                if run:
                    output.append(f'[Lines {run[0]}–{run[1]} already acknowledged: {run[2]}]\n')
                output.extend(lines[1+count:])
                raw_ref = store.save(rendered, kind='evidence-response')
                output.append(f'Full current returned range: {raw_ref}.\n')
                text = ''.join(output)
                if omitted and len(text) < len(rendered) and len(text) <= max_chars:
                    # Do not issue a full-range receipt for a reduced response.
                    return text, None, raw_ref, True
    if len(rendered) + 150 > max_chars:
        return rendered, None, None, False
    receipt, raw_ref = _issue(store, scope, 'context', key, rendered, source=source)
    return rendered + f'\nEvidence receipt {receipt}; returned view {raw_ref}.\n', receipt, raw_ref, False
