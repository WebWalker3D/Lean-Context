"""Compare captured diagnostic inventories, not inferred test execution."""
from __future__ import annotations

from collections import defaultdict, deque
import re

from .diagnostics import _load_report, archive_report, semantic_result, validate_target
from .diagnostic_types import DiagnosticReport
from .store import Store


def _family(report):
    if report.strategy in ('pytest-failures', 'test-success'):
        return 'pytest' if report.strategy == 'pytest-failures' or not report.summary.startswith('Ran ') else 'unittest'
    if report.strategy == 'structured':
        return report.summary.split(' diagnostic evidence:', 1)[0]
    return report.strategy


def _identity(item):
    return item.label, item.phase, item.status


def _evidence(item):
    # Even an equal signature cannot establish identical captured logs.
    return item.signature, item.traceback, item.message, item.detail


def _observed_passes(store, raw_ref, report):
    if _family(report) != 'pytest' or report.inventory_complete is not True:
        return set()
    from .pytest_parser import _ANSI, _PROGRESS, _XDIST_PROGRESS, _SECTION
    statuses = defaultdict(set)
    for raw in store.read(raw_ref).splitlines():
        line = _ANSI.sub('', raw).rstrip('\r\n')
        section = _SECTION.match(line)
        if section and section[1].strip() in ('FAILURES', 'ERRORS', 'short test summary info'):
            break
        match = _PROGRESS.match(line) or _XDIST_PROGRESS.match(line)
        if match:
            statuses[match['node'].rstrip()].add(match['status'])
    current_failures = {item.label for item in report.diagnostics}
    return {label for label, states in statuses.items()
            if states == {'PASSED'} and label not in current_failures}


def compare_inventory(store: Store, before: str, after: str, *,
                      max_chars: int = 6000, after_report: DiagnosticReport | None = None,
                      after_raw_ref: str | None = None) -> dict:
    """Compare explicit observations. Only displayed PASSED records prove a pass.

    No command is executed by this operation. IDs in output refer to the
    immutable before/after snapshots, not temporary regroupings.
    """
    validate_target(max_chars)
    old, old_raw = _load_report(store, before)
    if after_report is None:
        current, current_raw = _load_report(store, after)
    else:
        current, current_raw = after_report, after_raw_ref or after
    if _family(old) != _family(current):
        raise ValueError('Diagnostic families differ; compare like-for-like captures')
    before_ref = archive_report(store, old, raw_ref=old_raw)
    after_ref = archive_report(store, current, raw_ref=current_raw)
    # Pair exact matches first, including duplicates, before assigning changes.
    exact = defaultdict(deque)
    for i, item in enumerate(old.diagnostics):
        exact[(_identity(item), _evidence(item))].append(i)
    consumed = set()
    unmatched = []
    unchanged = []
    for item in current.diagnostics:
        candidates = exact.get((_identity(item), _evidence(item)))
        if candidates:
            i = candidates.popleft()
            consumed.add(i)
            unchanged.append((old.diagnostics[i].id, item.id))
        else:
            unmatched.append(item)
    identities = defaultdict(deque)
    for i, item in enumerate(old.diagnostics):
        if i not in consumed:
            identities[_identity(item)].append(i)
    changed, new = [], []
    for item in unmatched:
        candidates = identities.get(_identity(item))
        if candidates:
            i = candidates.popleft()
            consumed.add(i)
            changed.append((old.diagnostics[i].id, item))
        else:
            new.append(item)
    passed_nodes = _observed_passes(store, current_raw, current)
    passed, absent = [], []
    for i, item in enumerate(old.diagnostics):
        if i in consumed:
            continue
        # A setup/teardown error cannot be declared resolved from a call pass.
        target = passed if item.phase == 'call' and item.label in passed_nodes else absent
        target.append(item.id)
    counts = dict(previous=len(old.diagnostics), current=len(current.diagnostics),
                  unchanged=len(unchanged), changed=len(changed), new=len(new),
                  observed_passed=len(passed), not_observed=len(absent))
    parts = [
        f'[LeanContext differential diagnostics; explicit baseline; {counts["previous"]} -> {counts["current"]} observed records]\n',
        f'{counts["unchanged"]} unchanged; {counts["changed"]} changed evidence; {counts["new"]} newly observed; '
        f'{counts["observed_passed"]} prior records with observed PASSED; {counts["not_observed"]} prior records not observed.\n',
        f'Current summary: {current.summary}\n',
        f'Inventory completeness: before={old.inventory_complete}; after={current.inventory_complete}.\n',
        'Not observed does not mean fixed, executed or passing. Comparison does not establish identical test selection.\n',
        f'Before snapshot {before_ref}; after snapshot {after_ref}. Full inventories: diagnostics REF; '
        f'whole evidence: recall-many {after_ref} F1 (or D/G IDs).\n',
    ]
    if changed or new:
        parts.append('\nNew/changed current records (complete recognized index of changes):\n')
    for old_id, item in changed:
        parts.append(f'{item.id} changed from {old_id}: {item.status} {item.label} ({item.phase})\n')
    for item in new:
        parts.append(f'{item.id} new: {item.status} {item.label} ({item.phase})\n')
    for notice in current.notices:
        parts.append(f'NOTICE: {notice}\n')
    if passed:
        parts.append('Prior IDs with explicit passing observations: ' + ' '.join(passed) + '\n')
    # The old/unchanged mapping is available in structured output and in the
    # archived inventories, without repeating hundreds of IDs in plain text.
    reserve = 120
    used = sum(map(len, parts))
    deferred = []
    for item in [item for _, item in changed] + new:
        block = f'\n{item.id} whole captured evidence:\n{item.traceback or item.detail or item.message}\n'
        if used + len(block) + reserve <= max_chars:
            parts.append(block)
            used += len(block)
        else:
            deferred.append(item.id)
    if deferred:
        parts.append(f'{len(deferred)} whole new/changed evidence block(s) deferred; use current IDs above with recall-many.\n')
    return semantic_result(''.join(parts), max_chars=max_chars, ref=after_ref,
                           before_ref=before_ref, raw_ref=current_raw, counts=counts,
                           strategy='differential', unchanged=[list(pair) for pair in unchanged],
                           changed=[{'before': old_id, 'after': item.id} for old_id, item in changed],
                           new=[item.id for item in new], observed_passed=passed,
                           not_observed=absent, deferred=deferred,
                           inventory_complete=current.inventory_complete)
