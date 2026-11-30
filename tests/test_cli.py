import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]


class CLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def run_cli(self, *args, input=None):
        return subprocess.run([sys.executable, '-m', 'leancontext', *map(str,args)],
                              cwd=PROJECT, input=input, capture_output=True, text=True, timeout=15)

    def test_run_exit_propagation_and_exact_recall(self):
        r = self.run_cli('run','--root',self.root,'--state-dir',self.root/'state','--json','--',
                         sys.executable,'-c','import sys; print("sample"); sys.exit(9)')
        self.assertEqual(r.returncode,9,r.stderr)
        data=json.loads(r.stdout)
        r=self.run_cli('recall',data['stdout_ref'],'--root',self.root,'--state-dir',self.root/'state','--raw')
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(r.stdout,'sample\n')

    def test_bad_hook_input_fails_open(self):
        r=self.run_cli('hook','claude',input='not json')
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout),{})

    def test_batch_overall_failure_and_individual_details(self):
        path=self.root/'jobs.json'
        path.write_text(json.dumps([[sys.executable,'-c','print("fine")'],
                                    [sys.executable,'-c','raise SystemExit(4)']]))
        r=self.run_cli('batch',path,'--root',self.root,'--state-dir',self.root/'state')
        self.assertEqual(r.returncode,1,r.stderr)
        self.assertIn('exit=4',r.stdout)

    def test_report_includes_capture_recall_and_optional_session_comparison(self):
        state = self.root / 'state'
        r = self.run_cli('run', '--root', self.root, '--state-dir', state,
                         '--strategy', 'generic', '--json', '--',
                         sys.executable, '-c', 'print("progress\\n" * 1000)')
        self.assertEqual(r.returncode, 0, r.stderr)
        result = json.loads(r.stdout)
        r = self.run_cli('recall', result['stdout_ref'], '--root', self.root,
                         '--state-dir', state, '--lines', '2')
        self.assertEqual(r.returncode, 0, r.stderr)
        before, after = self.root / 'before.jsonl', self.root / 'after.jsonl'
        for path, name, tokens in ((before, 'baseline', 200), (after, 'treated', 100)):
            rows = [
                {'type': 'thread.started', 'thread_id': name},
                {'type': 'turn.completed', 'usage': {
                    'input_tokens': tokens, 'cached_input_tokens': 0, 'output_tokens': 20}},
            ]
            path.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')
        r = self.run_cli('report', '--root', self.root, '--state-dir', state,
                         '--session', after, '--baseline-session', before)
        self.assertEqual(r.returncode, 0, r.stderr)
        report = json.loads(r.stdout)
        self.assertEqual(report['total']['captures'], 1)
        self.assertEqual(report['total']['recovery_calls'], 1)
        self.assertGreater(report['by_strategy']['generic']['recovery_bytes'], 0)
        self.assertEqual(report['by_command']['python']['captures'], 1)
        self.assertEqual(report['observed_session_usage']['totals']['input_tokens'], 100)
        self.assertEqual(report['session_comparison']['metrics']['input_tokens']['reduction_pct'], 50)

    def test_doctor_canary_and_project_lifecycle(self):
        r = self.run_cli('setup', '--root', self.root, '--agent', 'both', '--hooks', '--mcp')
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_cli('doctor', '--root', self.root, '--canary')
        self.assertEqual(r.returncode, 0, r.stderr)
        report = json.loads(r.stdout)
        self.assertTrue(report['canary']['passed'])
        self.assertEqual(report['project']['agents']['codex']['status'], 'configured')
        r = self.run_cli('upgrade', '--root', self.root, '--agent', 'both', '--hooks', '--mcp')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(json.loads(r.stdout)['changed'])
        r = self.run_cli('uninstall', '--root', self.root, '--agent', 'both')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(json.loads(r.stdout)['changed'])

    def test_help_and_version(self):
        r=self.run_cli('--help')
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('serve',r.stdout)
        r=self.run_cli('--version')
        self.assertEqual(r.returncode,0)
        from leancontext import __version__
        self.assertIn(__version__,r.stdout)


if __name__ == '__main__':
    unittest.main()
