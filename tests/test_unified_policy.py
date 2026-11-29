"""Local integration tests for profiles, sessions, baselines and host attribution."""
from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from leancontext.baseline import baseline_key, previous_baseline
from leancontext.install import setup_project
from leancontext.policy import configure, effective, discover_root
from leancontext.runner import run_command, run_batch
from leancontext.sessions import change_session, resolve_scope
from leancontext.mcp import context_action, render_context
from leancontext.report import usage_report
from leancontext.store import Store


PROJECT=Path(__file__).resolve().parents[1]


class UnifiedPolicyTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.store=Store(self.root,self.root/'state')
        self.env={k:v for k,v in os.environ.items() if k not in ('LEANCONTEXT_SESSION_ID','LEANCONTEXT_EPOCH')}

    def test_profile_setup_dry_run_and_preserve_other_settings(self):
        (self.root/'AGENTS.md').write_text('Keep this project instruction.\n')
        launcher=[sys.executable,str(PROJECT/'leancontext_launcher.py')]
        plan=setup_project(self.root,'codex',launcher,profile='balanced',dry_run=True)
        self.assertTrue(plan['changed'])
        self.assertFalse((self.root/'.leancontext').exists())
        self.assertEqual(effective(self.root)['profile'],'conservative')
        setup_project(self.root,'codex',launcher,profile='balanced')
        self.assertEqual(effective(self.root)['profile'],'balanced')
        self.assertIn('Keep this project instruction.',(self.root/'AGENTS.md').read_text())
        configure(self.root,storage={'max_mb':23})
        configure(self.root,profile='aggressive')
        self.assertEqual(effective(self.root)['storage']['max_mb'],23)
        self.assertEqual(effective(self.root)['token_budget'],1000)
        self.assertEqual(effective(self.root,'conservative')['compare_last'],False)
        with self.assertRaises(ValueError):
            configure(self.root,storage={'max_mb':True})

    def test_profile_runner_and_context_override(self):
        configure(self.root,profile='balanced')
        args=[sys.executable,'-c','import os; os.write(1,b"OK")']
        result=run_command(args,store=self.store,env=self.env)
        self.assertEqual(result.profile,'balanced')
        self.assertEqual(result.strategy,'plain-small')
        self.assertEqual(result.text,'OK')
        normal=run_command(args,store=self.store,env=self.env,profile='conservative')
        self.assertEqual(normal.profile,'conservative')
        self.assertIn('exit=0',normal.text)
        (self.root/'src.py').write_text('def target():\n    return 1\n')
        q={'op':'inspect_symbol','symbol':'target','glob':'*.py'}
        first=context_action(self.store,q)
        second=context_action(self.store,q)
        self.assertGreaterEqual(second['scope']['reused'],1)
        noindex=context_action(self.store,{**q,'indexed':False})
        self.assertEqual(noindex['scope']['reused'],0)

    def test_session_epoch_batch_scope_and_receipts(self):
        first=change_session(self.store,'start','coding')
        sid,epoch=resolve_scope(self.store,'coding')
        self.assertEqual((sid,epoch),('coding',first['epoch']))
        code='print("evidence "*200)'
        args=[sys.executable,'-c',code]
        original=run_command(args,store=self.store,session_id=sid,env=self.env)
        self.assertTrue(original.evidence_receipt)
        second=run_batch([args,[sys.executable,'-c','print("other")']],store=self.store,
                         session_id=sid,known_refs=[original.evidence_receipt],jobs=2)
        self.assertTrue(second[0].evidence_deduplicated)
        report=usage_report(self.store,session_id=sid)
        self.assertEqual(report['total']['captures'],3)
        self.assertEqual(report['deduplicated_events'],1)
        reset=change_session(self.store,'reset',sid)
        self.assertNotEqual(reset['epoch'],epoch)
        self.assertRaises(ValueError,resolve_scope,self.store,sid,epoch)
        third=run_command(args,store=self.store,session_id=sid,known_refs=[original.evidence_receipt],env=self.env)
        self.assertFalse(third.evidence_deduplicated)
        self.assertEqual(usage_report(self.store,session_id=sid,epoch=reset['epoch'])['total']['captures'],1)
        change_session(self.store,'end',sid)
        self.assertRaises(ValueError,resolve_scope,self.store,sid)

    def test_differential_and_acknowledgement_cooperate(self):
        # The same comparison and exact raw streams are returned twice; the
        # command still executes and changes the counter on each invocation.
        old=''.join(f'a{i}.c:1:2: error: old {i}\n' for i in range(12))
        new=''.join(f'a{i}.c:1:2: error: new {i}\n'+'  '+'x'*140+'\n' for i in range(12))
        first=run_command([sys.executable,'-c',f'print({old!r})'],store=self.store,strategy='compiler',env=self.env)
        code=('from pathlib import Path; p=Path("count"); '
              'p.write_text(str(int(p.read_text())+1) if p.exists() else "1"); '
              f'print({new!r})')
        args=[sys.executable,'-c',code]
        kw={'store':self.store,'strategy':'compiler','compare_to':first.diagnostic_ref,
            'session_id':'legacy','epoch':'one','env':self.env}
        a=run_command(args,**kw)
        self.assertEqual(a.strategy,'differential')
        self.assertTrue(a.evidence_receipt)
        b=run_command(args,**kw,known_refs=[a.evidence_receipt])
        self.assertTrue(b.evidence_deduplicated)
        self.assertIn('Differential snapshots',b.text)
        self.assertEqual(a.comparison['counts'],b.comparison['counts'])
        self.assertEqual((self.root/'count').read_text(),'2')

    @unittest.skipUnless(importlib.util.find_spec('pytest'),'real pytest fixture requires pytest')
    def test_automatic_matching_baseline_and_selection_changes(self):
        configure(self.root,profile='balanced')
        self.env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTEST_ADDOPTS='',PYTEST_PLUGINS='',COLUMNS='100')
        fixture=self.root/'test_example.py'
        fixture.write_text('def test_alpha():\n    assert False\n\ndef test_beta():\n    assert True\n')
        argv=[sys.executable,'-m','pytest','-v','--color=no','test_example.py']
        one=run_command(argv,store=self.store,env=self.env)
        self.assertEqual(one.exit_code,1)
        self.assertIsNotNone(one.diagnostic_ref)
        self.assertIsNone(one.baseline_ref)
        key=baseline_key(self.store,argv,self.root,self.env,'auto',None)
        self.assertIsNotNone(key)
        self.assertIsNotNone(previous_baseline(self.store,key))
        fixture.write_text('def test_alpha():\n    assert True\n\ndef test_beta():\n    assert True\n')
        two=run_command(argv,store=self.store,env=self.env)
        self.assertEqual(two.exit_code,0)
        self.assertEqual(two.strategy,'differential')
        self.assertEqual(two.comparison['counts']['observed_passed'],1)
        self.assertEqual(two.baseline_ref,one.diagnostic_ref)
        other=run_command(argv+['-k','beta'],store=self.store,env=self.env)
        self.assertIsNone(other.baseline_ref)
        (self.root/'pytest.ini').write_text('[pytest]\naddopts = -ra\n')
        changed=run_command(argv,store=self.store,env=self.env)
        self.assertIsNone(changed.baseline_ref)
        self.assertIsNone(baseline_key(self.store,argv+['-c','external.ini'],self.root,self.env,'auto',None))
        self.assertEqual(usage_report(self.store)['automatic_baseline_events'],1)

    def test_inferred_root_subdir_preserves_cwd_and_profile_cli(self):
        configure(self.root,profile='balanced')
        sub=self.root/'src'
        sub.mkdir()
        self.assertEqual(discover_root(sub),self.root)
        env={**self.env,'PYTHONPATH':str(PROJECT)}
        argv=[sys.executable,'-m','leancontext','run','--state-dir',str(self.store.base),'--json','--',
              sys.executable,'-c','import os; print(os.getcwd())']
        child=subprocess.run(argv,cwd=sub,env=env,text=True,capture_output=True,timeout=20)
        self.assertEqual(child.returncode,0,child.stderr)
        result=json.loads(child.stdout)
        self.assertEqual(result['profile'],'balanced')
        self.assertEqual(Path(result['text'].strip()).resolve(),sub.resolve())

    def test_claude_hook_uses_registered_root_and_session_attribution(self):
        from leancontext.hooks import handle_claude_hook
        sub=self.root/'src'
        sub.mkdir()
        payload={'hook_event_name':'PostToolUse','tool_name':'Bash',
                 'cwd':str(sub),'session_id':'host-session',
                 'tool_input':{'command':'pytest -q'},'tool_response':{
                    'stdout':'progress\n'*5000,'stderr':'','interrupted':False,'isImage':False}}
        response=handle_claude_hook(payload,root=self.root,state_dir=self.store.base,max_chars=1200)
        self.assertIn('updatedToolOutput',response['hookSpecificOutput'])
        report=usage_report(self.store,session_id='host-session')
        self.assertEqual(report['total']['captures'],1)
        self.assertEqual(report['by_origin']['claude_hook'],1)
        # A host session ID is not an observed context epoch.
        self.assertEqual(usage_report(self.store,session_id='host-session',epoch='anything')['total']['captures'],0)
        outside=payload.copy()
        outside['cwd']=str(self.root.parent)
        self.assertEqual(handle_claude_hook(outside,root=self.root,state_dir=self.store.base),{})
