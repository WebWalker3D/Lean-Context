"""Regression tests for v0.5.1 frontier-benchmark integration fixes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from leancontext.audit import audit_paths
from leancontext.benchmark import benchmark, session_activity, _trial_env

LAUNCHER = [sys.executable, str(Path(__file__).resolve().parents[1]/'leancontext_launcher.py')]


def _write(path, records):
    path.write_text(''.join(json.dumps(r)+'\n' for r in records))
    return path


CLAUDE_STREAM = [
    {'type':'system','subtype':'init','model':'claude-opus-5-5','permissionMode':'bypassPermissions',
     'claude_code_version':'2.1.332','tools':['Bash','Read'],
     'mcp_servers':[{'name':'leancontext','status':'connected'}]},
    {'type':'assistant','timestamp':'2026-11-29T00:00:00Z','message':{'id':'m1','model':'claude-opus-5-5',
     'content':[{'type':'tool_use','id':'t1','name':'Bash',
                 'input':{'command':'python3 /opt/leancontext-0.5.0/leancontext.pyz run --root /w -- python -m pytest'}}],
     'usage':{'input_tokens':5,'cache_creation_input_tokens':100,'cache_read_input_tokens':1000,'output_tokens':20}}},
    # The same message is streamed again with a second content block.
    {'type':'assistant','timestamp':'2026-11-29T00:00:00Z','message':{'id':'m1','model':'claude-opus-5-5',
     'content':[{'type':'tool_use','id':'t2','name':'mcp__leancontext__context','input':{'op':'recall','ref':'a'*24}}],
     'usage':{'input_tokens':5,'cache_creation_input_tokens':100,'cache_read_input_tokens':1000,'output_tokens':20}}},
    {'type':'assistant','timestamp':'2026-11-29T00:00:01Z','message':{'id':'m2','model':'claude-opus-5-5',
     'content':[{'type':'tool_use','id':'t3','name':'Read','input':{'file_path':'/w/a.py'}},
                {'type':'text','text':'done'}],
     'usage':{'input_tokens':1,'cache_read_input_tokens':1200,'output_tokens':7}}},
    {'type':'result','subtype':'success','num_turns':3,'duration_ms':10,'is_error':False,
     'usage':{'input_tokens':6,'cache_creation_input_tokens':100,'cache_read_input_tokens':2200,'output_tokens':27,
              'output_tokens_details':{'thinking_tokens':4}}},
]

CODEX_STREAM = [
    {'type':'thread.started','thread_id':'th'},
    {'type':'turn.started'},
    {'type':'item.started','item':{'id':'i1','type':'command_execution','command':'pytest'}},
    {'type':'item.completed','item':{'id':'i1','type':'command_execution','command':'pytest','exit_code':1}},
    {'type':'item.completed','item':{'id':'i2','type':'mcp_tool_call','server':'leancontext','tool':'context',
                                     'arguments':{'op':'search'}}},
    {'type':'item.completed','item':{'id':'i3','type':'command_execution',
                                     'command':"/bin/bash -lc 'python3 /opt/leancontext-0.5.0/leancontext.pyz recall abc --root /w'"}},
    {'type':'item.completed','item':{'id':'i4','type':'file_change'}},
    # A path that merely contains the word is not LeanContext adoption.
    {'type':'item.completed','item':{'id':'i6','type':'command_execution',
                                     'command':'cat /tmp/-home-u-LeanContext/w/stockroom/money.py'}},
    {'type':'item.completed','item':{'id':'i5','type':'agent_message','text':'x'}},
    {'type':'turn.completed','usage':{'input_tokens':57416,'cached_input_tokens':46208,
                                      'cache_write_input_tokens':300,'output_tokens':169,
                                      'reasoning_output_tokens':12}},
]


class AuditFormatTests(unittest.TestCase):
    def test_codex_top_level_cache_write_counter(self):
        with TemporaryDirectory() as tmp:
            report = audit_paths([_write(Path(tmp)/'c.jsonl', CODEX_STREAM)])
            totals = report['totals']
            self.assertEqual(totals['input_tokens'],57416)
            self.assertEqual(totals['cached_input_tokens'],46208)
            self.assertEqual(totals['cache_creation_input_tokens'],300)
            self.assertEqual(totals['reasoning_output_tokens'],12)
            self.assertEqual(totals['total_tokens'],57416+169)

    def test_claude_result_summary_replaces_partial_message_snapshots(self):
        with TemporaryDirectory() as tmp:
            report = audit_paths([_write(Path(tmp)/'c.jsonl', CLAUDE_STREAM)])
            totals = report['totals']
            self.assertEqual(totals['input_tokens'],6+100+2200)
            self.assertEqual(totals['output_tokens'],27)
            self.assertEqual(totals['reasoning_output_tokens'],4)
            self.assertEqual(report['sessions'][0]['source'],['claude_result'])
            self.assertFalse(any('alternative usage' in w for w in report.get('warnings',[])))

    def test_claude_stream_partial_output_uses_result_totals(self):
        # Observed in claude 2.1.332 stream-json: block-time snapshots report
        # output_tokens 24 and 2 while the result reports 395 (52 thinking).
        stream = [
            {'type':'assistant','session_id':'s','message':{'id':'a','content':[],'usage':
                {'input_tokens':3,'cache_read_input_tokens':100,'output_tokens':24}}},
            {'type':'assistant','session_id':'s','message':{'id':'b','content':[],'usage':
                {'input_tokens':2,'cache_creation_input_tokens':50,'output_tokens':2}}},
            {'type':'result','session_id':'s','uuid':'r','modelUsage':{'claude-opus-5-5':{}},
             'usage':{'input_tokens':5,'cache_creation_input_tokens':50,'cache_read_input_tokens':100,
                      'output_tokens':395,'output_tokens_details':{'thinking_tokens':52}}},
        ]
        with TemporaryDirectory() as tmp:
            report = audit_paths([_write(Path(tmp)/'c.jsonl', stream)])
        totals = report['totals']
        self.assertEqual(totals['input_tokens'],155)
        self.assertEqual(totals['cached_input_tokens'],100)
        self.assertEqual(totals['cache_creation_input_tokens'],50)
        self.assertEqual(totals['output_tokens'],395)
        self.assertEqual(totals['reasoning_output_tokens'],52)
        self.assertEqual(totals['total_tokens'],550)
        self.assertEqual(report['groups'][0]['model'],'claude-opus-5-5')
        self.assertTrue(any('partial per-block snapshot' in w for w in report['warnings']))

    def test_claude_transcript_without_result_unchanged(self):
        with TemporaryDirectory() as tmp:
            report = audit_paths([_write(Path(tmp)/'c.jsonl', CLAUDE_STREAM[:4])])
        self.assertEqual(report['totals']['output_tokens'],27)
        self.assertIsNone(report['totals']['reasoning_output_tokens'])


class ActivityTests(unittest.TestCase):
    def test_claude_activity(self):
        with TemporaryDirectory() as tmp:
            a = session_activity(_write(Path(tmp)/'c.jsonl', CLAUDE_STREAM))
        self.assertEqual(a['harness'],'claude')
        self.assertEqual(a['tool_calls'],3)
        self.assertEqual(a['leancontext_calls'],2)
        self.assertEqual(a['leancontext_calls_by_kind'],{'mcp':1,'shell':1})
        self.assertEqual(a['leancontext_recall_calls'],1)
        self.assertEqual(a['claude_init']['mcp_servers'],[('leancontext','connected')])
        self.assertEqual(a['claude_result']['thinking_tokens'],4)
        self.assertEqual(a['claude_result']['usage']['cache_read_input_tokens'],2200)

    def test_codex_activity(self):
        with TemporaryDirectory() as tmp:
            a = session_activity(_write(Path(tmp)/'c.jsonl', CODEX_STREAM))
        self.assertEqual(a['harness'],'codex')
        self.assertEqual(a['tool_calls'],5)
        self.assertEqual(a['tool_calls_by_kind'],{'file_change':1,'mcp':1,'shell':3})
        self.assertEqual(a['leancontext_calls'],2)
        self.assertEqual(a['leancontext_recall_calls'],1)

    def test_host_session_variables_dropped(self):
        fake = {'PATH':'/usr/bin','CLAUDECODE':'1','CLAUDE_CODE_SESSION_ID':'s','CLAUDE_EFFORT':'high',
                'CLAUDE_CODE_USE_BEDROCK':'0','LEANCONTEXT_SESSION_ID':'x','HOME':'/h'}
        with mock.patch.dict(os.environ, fake, clear=True):
            env, dropped = _trial_env(Path('/c'))
        self.assertEqual(dropped,['CLAUDECODE','CLAUDE_CODE_SESSION_ID','CLAUDE_EFFORT','LEANCONTEXT_SESSION_ID'])
        self.assertEqual(env['CLAUDE_CODE_USE_BEDROCK'],'0')
        self.assertEqual(env['LEANCONTEXT_CACHE_HOME'],str(Path('/c')))
        self.assertNotIn('CLAUDECODE',env)
        with mock.patch.dict(os.environ, fake, clear=True):
            env, _ = _trial_env(Path('/c'),{'PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1'})
        self.assertEqual(env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'],'1')


@unittest.skipUnless(shutil.which('git'),'Git required')
class TreatmentActivationTests(unittest.TestCase):
    def test_balanced_profile_placeholders_and_external_verifier(self):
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
            # The fake agent records what it observes; it is not a provider trial.
            agent = ('import json,os,sys; from pathlib import Path; '
                     'w,m,c=sys.argv[1],sys.argv[2],sys.argv[3]; '
                     'cfg=Path(".leancontext/config.json"); '
                     'Path("seen.json").write_text(json.dumps({"cwd":os.getcwd(),"w":w,"m":json.loads(Path(m).read_text()),'
                     '"profile":json.loads(cfg.read_text())["profile"] if cfg.exists() else None,'
                     '"claudecode":os.environ.get("CLAUDECODE"),"cache":os.environ.get("LEANCONTEXT_CACHE_HOME")})); '
                     'print(json.dumps({"type":"system","subtype":"init","mcp_servers":[]}))')
            verifier = ('import json,os,sys; from pathlib import Path; '
                        'w=Path(sys.argv[1]); assert Path(os.getcwd())!=w; '
                        'assert json.loads((w/"seen.json").read_text())["w"]==str(w)')
            manifest = root/'manifest.json'
            manifest.write_text(json.dumps({'repo':str(repo),'commit':commit,'agent':'claude',
                'agent_argv':[sys.executable,'-c',agent,'{worktree}','{mcp_config}','{cache_home}','{prompt}'],
                'prompt':'task','verify_argv':[sys.executable,'-c',verifier,'{worktree}'],
                'verify_outside_worktree':True,'profile':'balanced','treatment_launcher':LAUNCHER,'mcp':True,
                'repetitions':1,'seed':3,'timeout':30,'verify_timeout':30,'stdout_is_session':True,
                'worktree_root':str(root/'neutral')}))
            out = root/'out'
            with mock.patch.dict(os.environ,{'CLAUDECODE':'1'}):
                result = benchmark(manifest,out,['/nonexistent/launcher'],apply=True)
            self.assertEqual(result['summary']['baseline']['passed'],1)
            self.assertEqual(result['summary']['treatment']['passed'],1)
            report = json.loads((out/'report.json').read_text())
            by_arm = {t['arm']:t for t in report['trials']}
            self.assertEqual(by_arm['treatment']['profile'],'balanced')
            self.assertIsNone(by_arm['baseline']['profile'])
            self.assertIn('CLAUDECODE',by_arm['treatment']['dropped_host_env'])
            diff = (out/'pair-01-treatment'/'tracked.diff').read_text()
            self.assertIn('leancontext',diff.casefold())
            # The pinned treatment launcher, not the harness launcher, is installed.
            self.assertIn(LAUNCHER[1],diff)
            self.assertNotIn('/nonexistent/launcher',diff)
            self.assertEqual(json.loads((out/'pair-01-baseline'/'no-mcp.json').read_text()),{'mcpServers':{}})
            self.assertFalse((out/'pair-01-treatment'/'no-mcp.json').exists())
            # Neutral worktree paths never reveal the arm and are cleaned up.
            for trial in report['trials']:
                self.assertTrue(trial['cleanup_ok'])
            self.assertEqual(list((root/'neutral').iterdir()),[])
            self.assertNotIn('baseline',(out/'pair-01-baseline'/'tracked.diff').read_text())

    def test_treatment_argv_only_in_treatment(self):
        from leancontext.benchmark import _substitute
        values = {'{prompt}':'p','{worktree}':'/w','{mcp_config}':'/m','{cache_home}':'/c'}
        argv = ['codex','-C','{worktree}','{treatment_args}','{prompt}']
        extra = ['-c','mcp_servers.leancontext.args=["serve","--root","{worktree}"]']
        self.assertEqual(_substitute(argv,values,extra),
                         ['codex','-C','/w','-c','mcp_servers.leancontext.args=["serve","--root","/w"]','p'])
        self.assertEqual(_substitute(argv,values),['codex','-C','/w','p'])
        with TemporaryDirectory() as tmp:
            manifest = Path(tmp)/'m.json'
            manifest.write_text(json.dumps({'repo':tmp,'commit':'0'*40,'agent':'codex','agent_argv':['x','{prompt}'],
                                            'verify_argv':['y'],'prompt':'p','treatment_argv':['-c','a=1']}))
            with self.assertRaises(ValueError):
                benchmark(manifest,Path(tmp)/'o',LAUNCHER)

    def test_rejects_unknown_profile(self):
        with TemporaryDirectory() as tmp:
            manifest = Path(tmp)/'m.json'
            manifest.write_text(json.dumps({'repo':tmp,'commit':'0'*40,'agent':'codex','agent_argv':['x','{prompt}'],
                                            'verify_argv':['y'],'prompt':'p','profile':'turbo'}))
            with self.assertRaises(ValueError):
                benchmark(manifest,Path(tmp)/'o',LAUNCHER)


if __name__ == '__main__':
    unittest.main()
