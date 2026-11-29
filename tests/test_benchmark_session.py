import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from leancontext.benchmark import benchmark
from leancontext.report import usage_report
from leancontext.store import Store


class SessionReportTests(unittest.TestCase):
    def test_scoped_ledgers_and_source_recovery_not_double_counted(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            store = Store(root,root/'state')
            one = store.scoped('one','a')
            ref = store.save('source')
            one.record({'operation':'run','original_bytes':1000,'emitted_bytes':100,
                        'command_family':'pytest','strategy':'generic'})
            one.record({'operation':'context_read','baseline_view_bytes':500,'emitted_bytes':100,
                        'evidence_deduplicated':True,'artifact_refs':[ref]})
            one.record({'operation':'recall','ref':ref,'emitted_bytes':60})
            store.scoped('two','a').record({'operation':'run','original_bytes':999,'emitted_bytes':99})
            store.record({'operation':'run','original_bytes':50,'emitted_bytes':5})
            report = usage_report(store,session_id='one',epoch='a')
            self.assertEqual(report['total']['net_bytes_avoided'],900)
            self.assertEqual(report['source_context']['total']['net_bytes_avoided'],340)
            self.assertEqual(report['coverage']['excluded_session_events'],2)
            self.assertEqual(report['deduplicated_events'],1)
            self.assertEqual(report['source_context']['total']['recovery_calls'],1)
            self.assertEqual(report['total']['recovery_calls'],0)


@unittest.skipUnless(shutil.which('git'),'Git required for real worktree fixture')
class BenchmarkTests(unittest.TestCase):
    def test_dry_run_and_real_local_paired_fixture(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root/'repo'
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(['git','-C',str(repo),*args],text=True).strip()
            git('init','-q')
            git('config','user.email','fixture@example.invalid')
            git('config','user.name','Fixture')
            (repo/'base.txt').write_text('frozen\n')
            git('add','base.txt')
            git('commit','-qm','fixture')
            commit = git('rev-parse','HEAD')
            # Fake agent reports real-shaped observed counters; it is never a
            # provider benchmark. The verifier independently checks its edit.
            code = ('import json; from pathlib import Path; '
                    'assert not Path("answer.txt").exists(); '
                    't=Path("AGENTS.md").exists(); Path("answer.txt").write_text("correct"); '
                    'print(json.dumps({"type":"thread.started","thread_id":"fixture"})); '
                    'print(json.dumps({"type":"turn.completed","usage":{"input_tokens":50 if t else 100,'
                    '"cached_input_tokens":0,"output_tokens":10}}))')
            manifest = root/'manifest.json'
            manifest.write_text(json.dumps({'repo':str(repo),'commit':commit,'agent':'codex',
                'agent_argv':[sys.executable,'-c',code,'{prompt}'],'prompt':'fixed task',
                'verify_argv':[sys.executable,'-c','from pathlib import Path; assert Path("answer.txt").read_text()=="correct"'],
                'repetitions':1,'seed':5,'timeout':20,'verify_timeout':20,'stdout_is_session':True}))
            out = root/'results'
            launcher = [sys.executable,str(Path(__file__).resolve().parents[1]/'leancontext_launcher.py')]
            plan = benchmark(manifest,out,launcher)
            self.assertTrue(plan['dry_run'])
            self.assertFalse(out.exists())
            result = benchmark(manifest,out,launcher,apply=True)
            self.assertEqual(result['summary']['baseline']['passed'],1)
            self.assertEqual(result['summary']['treatment']['passed'],1)
            self.assertEqual(result['summary']['baseline']['observed_totals']['input_tokens'],100)
            self.assertEqual(result['summary']['treatment']['observed_totals']['input_tokens'],50)
            report = json.loads((out/'report.json').read_text())
            self.assertEqual(len(report['trials']),2)
            self.assertTrue(all(t['cleanup_ok'] for t in report['trials']))
            self.assertTrue(all((out/f"pair-01-{t['arm']}"/'local-cache').is_dir() for t in report['trials']))
            self.assertFalse((repo/'answer.txt').exists())
            self.assertEqual(git('rev-parse','HEAD'),commit)
