import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'benchmarks' / 'frontier'))
import run_program  # noqa: E402


class TreatmentSelectionTests(unittest.TestCase):
    def _manifest(self, host, treatment):
        with tempfile.TemporaryDirectory() as tmp:
            return run_program.manifest(host, 'debug', '/r', 'c', Path(tmp), 1, Path(tmp) / 'w',
                                        prompt='p', verify=['/usr/bin/true'], treatment=treatment)

    def test_v050_keeps_codex_mcp_overrides(self):
        m = self._manifest('codex', '0.5.0')
        self.assertIn('{treatment_args}', m['agent_argv'])
        self.assertIn('treatment_argv', m)
        self.assertNotIn('mcp', m)
        self.assertEqual(Path(m['treatment_launcher'][1]).parts[-2:], ('leancontext-0.5.0', 'leancontext.pyz'))

    def test_v051_is_wrapper_only_with_identical_arm_argv(self):
        for host in ('codex', 'claude'):
            m = self._manifest(host, '0.5.1')
            self.assertNotIn('{treatment_args}', m['agent_argv'])
            self.assertNotIn('treatment_argv', m)
            self.assertIs(m['mcp'], False)
            self.assertEqual(Path(m['treatment_launcher'][1]).parts[-2:], ('leancontext-0.5.1', 'leancontext.pyz'))
            json.dumps(m)


if __name__ == '__main__':
    unittest.main()
