import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from leancontext.report import command_family, usage_report
from leancontext.store import Store


class UsageReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.store = Store(root, root / 'state')

    def capture(self, original, emitted, command='pytest', strategy='pytest-failures', **extra):
        self.store.record(dict(operation='run', original_bytes=original, emitted_bytes=emitted,
                               command_family=command, strategy=strategy, capture_complete=True, **extra))

    def test_capture_savings_recovery_expansion_and_other_output(self):
        ref = self.store.save('raw evidence')
        self.capture(4000, 400, artifact_refs=[ref])
        self.capture(20, 100, command='git status', strategy='generic')
        self.store.record(dict(operation='recall_many', ref=ref, emitted_bytes=400))
        self.store.record(dict(operation='diagnostics', ref=ref, emitted_bytes=100))
        self.store.record(dict(operation='context_read', emitted_bytes=500))
        result = usage_report(self.store)
        self.assertEqual(result['total']['gross_bytes_avoided'], 3520)
        self.assertEqual(result['total']['net_bytes_avoided'], 3020)
        self.assertEqual(result['total']['estimated_net_tokens_avoided'], 755)
        self.assertEqual(result['total']['expanded_captures'], 1)
        self.assertEqual(result['by_command']['git status']['net_bytes_avoided'], -80)
        self.assertEqual(result['by_strategy']['pytest-failures']['recovery_bytes'], 500)
        self.assertEqual(result['coverage']['other_emitted_bytes'], 500)
        self.assertEqual(result['total']['recovery_calls'], 2)

    def test_shared_artifacts_are_charged_globally_without_guessing(self):
        ref = self.store.save('same bytes')
        self.capture(800, 200, artifact_refs=[ref])
        self.capture(800, 200, command='cargo test', artifact_refs=[ref])
        self.store.record(dict(operation='recall', ref=ref, emitted_bytes=100))
        result = usage_report(self.store)
        self.assertEqual(result['total']['net_bytes_avoided'], 1100)
        self.assertEqual(result['unattributed_recovery']['command']['bytes'], 100)
        self.assertEqual(result['unattributed_recovery']['strategy']['bytes'], 0)
        self.assertEqual(result['by_strategy']['pytest-failures']['recovery_bytes'], 100)

    def test_legacy_unknown_missing_and_malformed_events(self):
        self.store.record(dict(operation='run', original_bytes=100, emitted_bytes=40))
        self.store.record(dict(operation='run', original_bytes=True, emitted_bytes=20))
        self.store.record(dict(operation='recall'))
        (self.store.base / 'events' / 'bad.json').write_text('[]')
        result = usage_report(self.store)
        self.assertEqual(result['by_command']['unknown']['gross_bytes_avoided'], 60)
        self.assertEqual(result['coverage']['unpaired_captures'], 1)
        self.assertEqual(result['coverage']['unpaired_capture_emitted_bytes'], 20)
        self.assertEqual(result['coverage']['recovery_without_byte_count'], 1)
        self.assertEqual(result['coverage']['unreadable_events'], 1)
        self.assertTrue(result['warnings'])

    def test_empty_and_recovery_only_report(self):
        self.assertIsNone(usage_report(self.store)['total']['net_reduction_pct'])
        self.store.record(dict(operation='recall', emitted_bytes=80))
        report = usage_report(self.store)
        self.assertEqual(report['total']['estimated_net_tokens_avoided'], -20)
        self.assertIsNone(report['total']['net_reduction_pct'])
        self.assertEqual(report['unattributed_recovery']['command']['bytes'], 80)

    def test_labels_do_not_include_paths_arguments_or_secrets(self):
        self.assertEqual(command_family([r'C:\Python\python3.12.exe', '-m', 'pytest', '--secret=abc']), 'python -m pytest')
        self.assertEqual(command_family(['npm', 'run', 'build', 'secret']), 'npm build')
        self.assertEqual(command_family(['/secret/path/custom-tool', 'secret']), 'other')
        self.assertEqual(command_family(['git', '-C', '/private/location', 'status']), 'git')
        self.assertEqual(command_family(['npm', 'run', 'private-script']), 'npm')

    def test_baseline_requires_treatment(self):
        with self.assertRaises(ValueError):
            usage_report(self.store, baseline_paths=[Path('baseline.jsonl')])


if __name__ == '__main__':
    unittest.main()
