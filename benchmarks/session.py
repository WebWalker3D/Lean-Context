"""Deterministic local payload comparison for repeated diagnostic observations."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from leancontext.budget import TokenBudget
from leancontext.diagnostic_types import Diagnostic, DiagnosticReport
from leancontext.diagnostics import archive_report, render_report
from leancontext.differential import compare_inventory
from leancontext.store import Store


def demonstrate(encoding=None):
    meter = TokenBudget(encoding=encoding)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        store = Store(root,root/'state')
        def item(i, changed=False):
            label = f'tests/test_work.py::test_{i:04d}'
            body = (f'{label}\n    assert result == expected\n'
                    f'E AssertionError: {"changed" if changed else "original"} value {i}\n')
            return Diagnostic(f'F{i+1}',label,'FAILED',body,traceback=body,phase='call')
        old = DiagnosticReport('pytest-failures','1002 failed',tuple(item(i) for i in range(1002)),
                               inventory_complete=True,expected_count=1002)
        new = DiagnosticReport('pytest-failures','923 failed',tuple(item(i,i>=920) for i in range(923)),
                               inventory_complete=True,expected_count=923)
        old_ref = archive_report(store,old,raw_ref=store.save('synthetic prior capture'))
        new_ref = archive_report(store,new,raw_ref=store.save('synthetic current capture; absent tests have no pass evidence'))
        before = render_report(old,ref=old_ref)['text']
        after = render_report(new,ref=new_ref)['text']
        delta = compare_inventory(store,old_ref,new_ref)
        baseline = len((before+after).encode('utf-8'))
        treatment = len((before+delta['text']).encode('utf-8'))
        return {'workload':'synthetic repeated diagnostic inventory; two observations; no model calls',
                'counts':delta['counts'],'first_view_bytes':len(before.encode('utf-8')),
                'current_full_view_bytes':len(after.encode('utf-8')),
                'current_delta_view_bytes':len(delta['text'].encode('utf-8')),
                'two_view_baseline_bytes':baseline,'two_view_treatment_bytes':treatment,
                'two_view_reduction_pct':round(100*(baseline-treatment)/baseline,2),
                'token_method':meter.method,
                'two_view_baseline_tokens':meter.count(before)+meter.count(after),
                'two_view_treatment_tokens':meter.count(before)+meter.count(delta['text']),
                'limits':'No follow-up recall or provider envelopes included; absent tests are not proven fixed.'}


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--encoding',choices=['o200k_base','cl100k_base'])
    args=p.parse_args()
    print(json.dumps(demonstrate(args.encoding),indent=2))
