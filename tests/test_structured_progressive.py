import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from leancontext.compact import compact
from leancontext.diagnostic_types import Diagnostic, DiagnosticReport
from leancontext.diagnostics import analyze, archive_report, diagnose, render_report
from leancontext.recall import recall_many
from leancontext.store import Store


class StructuredProgressiveTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root, self.root / 'state')

    def test_supported_families_retain_literal_evidence(self):
        fixtures = [
            (['npx', 'jest'], 'FAIL src/a.test.js\n  ● adds correctly\n    Expected 1, got 2\n', 'adds correctly'),
            (['vitest'], ' FAIL  src/a.test.ts > suite > test\nAssertionError: bad\n', 'src/a.test.ts'),
            (['npx', 'playwright', 'test'], '  1) [chromium] › example.spec.ts:5 › loads\n    Error: timeout\n', 'chromium'),
            (['cargo', 'test'], '---- a::b stdout ----\nthread panicked\n---- c stdout ----\nassertion failed\n', 'a::b'),
            (['go', 'test', './...'], '--- FAIL: TestThing (0.01s)\n    a_test.go:12: bad\nFAIL\n', 'TestThing'),
            (['ruff', 'check'], 'a.py:2:1: F401 unused import\nFound 1 error.\n', 'F401'),
            (['eslint', '.'], '/src/a.js\n  1:2  error  no thing  no-undef\n', 'no-undef'),
            (['git', 'fetch'], 'fatal: remote unavailable\n', 'remote unavailable'),
            (['gh', 'run', 'view', '5', '--log-failed'], 'build  2026-11-28T12:00:00Z ##[error]Compilation failed\n', 'Compilation failed'),
            (['docker', 'logs', 'api'], 'INFO starting\nERROR failed to bind\n', 'failed to bind'),
            (['journalctl'], 'Nov 28 12:00:00 host[12]: ERROR bad\n', 'ERROR bad'),
            (['docker', 'compose', 'logs'], '{"level":"error","message":"failed"}\n', 'failed'),
        ]
        for argv, raw, needle in fixtures:
            with self.subTest(argv=argv):
                parsed = analyze(raw, metadata={'argv': argv}, strategy='structured')
                self.assertIsNotNone(parsed)
                self.assertIsNone(parsed.inventory_complete)
                self.assertIn(needle, parsed.diagnostics[0].detail)
                view = compact(raw, store=self.store, metadata={'argv': argv}, strategy='structured')
                self.assertEqual(view.strategy, 'structured')
                self.assertEqual(self.store.read_bytes(view.ref), raw.encode())
                self.assertIn(needle, recall_many(self.store, view.diagnostic_ref,
                                                 selectors=[parsed.diagnostics[0].id])['text'])

    def test_no_invented_diagnostics_or_source_rewriting(self):
        raw = 'ERROR failed\nFAIL src/a.test.js\n'
        self.assertIsNone(analyze(raw, strategy='structured', metadata={'argv': ['cat', 'a']}))
        self.assertIsNone(analyze('no errors found\n', strategy='structured',
                                  metadata={'argv': ['docker', 'logs', 'a']}))
        self.assertEqual(compact(raw, store=self.store, metadata={'argv': ['git', 'diff']}).strategy, 'source')

    def test_progressive_keeps_complete_index_and_defers_whole_groups(self):
        records = tuple(Diagnostic(id=f'F{i}', label=f'test_{i}', status='FAILED',
                                   detail=f'FULL-{i}:' + str(i)*500,
                                   traceback=f'FULL-{i}:' + str(i)*500)
                        for i in range(1, 9))
        report = DiagnosticReport('pytest-failures', '8 failed', records, inventory_complete=True)
        raw = self.store.save('raw')
        ref = archive_report(self.store, report, raw_ref=raw)
        full = render_report(report, ref=ref, max_chars=1500)
        progressive = render_report(report, ref=ref, max_chars=1500, progressive=True)
        self.assertEqual(len(progressive['diagnostics']), 8)
        self.assertLess(len(progressive['text']), len(full['text']))
        self.assertTrue(progressive['deferred_groups'])
        for i, item in enumerate(records, 1):
            self.assertIn(item.label, progressive['text'])
            self.assertIn(item.traceback, full['text'])
            if f'G{i}' in progressive['deferred_groups']:
                self.assertNotIn(f'FULL-{i}:', progressive['text'])
                self.assertIn(item.traceback, recall_many(self.store, ref, selectors=[f'G{i}'])['text'])
            else:
                self.assertIn(item.traceback, progressive['text'])
        result = diagnose(self.store, ref, max_chars=512, progressive=True)
        self.assertTrue(result['budget_exceeded'])
        self.assertEqual(len(result['diagnostics']), 8)
        self.assertIn('Progressive mode', result['text'])

    def test_progressive_run_cli_and_mcp(self):
        from leancontext.runner import run_command
        from leancontext.mcp import context_action, render_result
        import sys
        raw = ''.join(f'--- FAIL: Test{i} (0.01s)\n' + 'trace '*200 + '\n' for i in range(6))
        # Explicit structured parsing needs the actual command family. Exercise
        # runner plumbing with a recognized compiler transcript instead.
        compiler = ''.join(f'a{i}.c:1:2: error: missing {i}\n' + '  ' + 'x'*1200 + '\n' for i in range(6))
        result = run_command([sys.executable, '-c', f'print({compiler!r})'],
                             store=self.store, max_chars=1200, strategy='compiler', progressive=True)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.diagnostic_count, 6)
        self.assertTrue(result.deferred_groups)
        obj = context_action(self.store, {'op': 'diagnostics', 'ref': result.diagnostic_ref,
                                          'max_chars': 512, 'progressive': True})
        self.assertEqual(len(obj['diagnostics']), 6)
        self.assertIn('D6', render_result(obj, 512))
        with self.assertRaises(ValueError):
            context_action(self.store, {'op': 'recall', 'ref': result.diagnostic_ref, 'progressive': True})


if __name__ == '__main__':
    unittest.main()
