from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

from leancontext.diagnostic_types import Diagnostic, DiagnosticReport
from leancontext.diagnostics import archive_report
from leancontext.differential import compare_inventory
from leancontext.evidence import context_evidence, validate_scope
from leancontext.repository import Repository
from leancontext.runner import run_command
from leancontext.store import Store


class DifferentialEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = Store(self.root, self.root / 'state')

    def snapshot(self, records, raw='', complete=True):
        report = DiagnosticReport('pytest-failures', f'{len(records)} failed',
                                  tuple(records), inventory_complete=complete)
        return archive_report(self.store, report, raw_ref=self.store.save(raw))

    def record(self, i, label, detail):
        return Diagnostic(f'F{i}', label, 'FAILED', detail, traceback=detail, phase='call')

    def test_differential_distinguishes_changed_new_and_absent_from_pass(self):
        old = self.snapshot([self.record(1,'t.py::a','same'), self.record(2,'t.py::b','old'),
                             self.record(3,'t.py::c','absent'), self.record(4,'t.py::d','pass')])
        new = self.snapshot([self.record(1,'t.py::b','new'), self.record(2,'t.py::a','same'),
                             self.record(3,'t.py::e','novel')],
                            't.py::d PASSED [ 50%]\n')
        delta = compare_inventory(self.store, old, new)
        self.assertEqual(delta['counts'], dict(previous=4,current=3,unchanged=1,changed=1,new=1,
                                              observed_passed=1,not_observed=1))
        self.assertEqual(delta['observed_passed'], ['F4'])
        self.assertEqual(delta['not_observed'], ['F3'])
        self.assertEqual(delta['changed'], [{'before':'F2','after':'F1'}])
        self.assertIn('novel', delta['text'])
        incomplete = self.snapshot([], 't.py::d PASSED [100%]\n', complete=False)
        self.assertEqual(compare_inventory(self.store, old, incomplete)['counts']['observed_passed'], 0)

    def test_duplicate_records_are_paired_exactly_first(self):
        old = self.snapshot([self.record(1,'x','A'), self.record(2,'x','B')])
        new = self.snapshot([self.record(1,'x','B'), self.record(2,'x','C')])
        delta = compare_inventory(self.store, old, new)
        self.assertEqual(delta['unchanged'], [['F2','F1']])
        self.assertEqual(delta['changed'], [{'before':'F1','after':'F2'}])

    def test_command_runs_every_time_and_context_epoch_is_explicit(self):
        code = ('from pathlib import Path; p=Path("counter"); '
                'p.write_text(str(int(p.read_text())+1) if p.exists() else "1"); '
                'print("long evidence "*50)')
        kw = dict(store=self.store, strategy='generic', session_id='s', epoch='e')
        a = run_command([sys.executable,'-c',code], **kw)
        self.assertIsNotNone(a.evidence_receipt)
        b = run_command([sys.executable,'-c',code], **kw, known_refs=[a.evidence_receipt])
        self.assertTrue(b.evidence_deduplicated)
        self.assertLess(len(b.text),len(a.text))
        self.assertEqual(self.store.read_bytes(a.stdout_ref),self.store.read_bytes(b.stdout_ref))
        self.assertEqual((self.root/'counter').read_text(),'2')
        c = run_command([sys.executable,'-c',code], **{**kw,'epoch':'new'}, known_refs=[a.evidence_receipt])
        self.assertFalse(c.evidence_deduplicated)
        self.assertEqual((self.root/'counter').read_text(),'3')

    def test_source_overlap_and_changed_file_invalidation(self):
        p = self.root/'a.py'
        p.write_text('\n'.join(f'line_{i} = "' + 'x'*65+'"' for i in range(1,31))+'\n')
        repo = Repository(self.root)
        a = repo.read('a.py',1,15,max_chars=4000)
        first, receipt, _, dedup = context_evidence(self.store,validate_scope('s','e',[]),'read',a,a['text'],max_chars=4000)
        self.assertTrue(receipt)
        b = repo.read('a.py',8,22,max_chars=4000)
        text, _, raw_ref, dedup = context_evidence(self.store,validate_scope('s','e',[receipt]),'read',b,b['text'],max_chars=4000)
        self.assertTrue(dedup)
        self.assertNotIn('line_8 =',text)
        self.assertIn('line_22 =',text)
        self.assertEqual(self.store.read(raw_ref),b['text'])
        p.write_text(p.read_text().replace('line_8 =','changed_8 ='))
        changed = repo.read('a.py',8,22,max_chars=4000)
        text, _, _, dedup = context_evidence(self.store,validate_scope('s','e',[receipt]),'read',changed,changed['text'],max_chars=4000)
        self.assertFalse(dedup)
        self.assertIn('changed_8 =',text)

    def test_run_compare_and_mcp_delta_preserve_current_snapshot(self):
        from leancontext.mcp import context_action
        before = 'a.c:1:2: error: missing first\nb.c:2:2: error: missing second\n'
        after = 'a.c:1:2: error: missing first\nb.c:2:2: error: changed second\n'
        kw = dict(store=self.store,strategy='compiler')
        a = run_command([sys.executable,'-c',f'print({before!r})'],**kw)
        b = run_command([sys.executable,'-c',f'print({after!r})'],**kw,compare_to=a.diagnostic_ref)
        self.assertEqual(b.strategy,'differential')
        self.assertEqual(b.comparison['counts']['changed'],1)
        self.assertEqual(b.comparison['counts']['unchanged'],1)
        self.assertEqual(b.exit_code,0)
        self.assertIn('changed second',self.store.read(b.stdout_ref))
        delta = context_action(self.store,{'op':'diff_diagnostics','before_ref':a.diagnostic_ref,'after_ref':b.diagnostic_ref})
        self.assertEqual(delta['counts'],b.comparison['counts'])

    def test_synthetic_two_observation_benchmark(self):
        from benchmarks.session import demonstrate
        result = demonstrate()
        self.assertEqual(result['counts']['unchanged'],920)
        self.assertEqual(result['counts']['not_observed'],79)
        self.assertGreater(result['two_view_reduction_pct'],30)
        self.assertLess(result['current_delta_view_bytes'],result['current_full_view_bytes']//10)

    def test_missing_scope_refused(self):
        with self.assertRaises(ValueError):
            validate_scope('s',None,[])
