"""Regression coverage for benchmark-identified integration overhead; no models."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from leancontext.install import setup_project, inspect_project
from leancontext.mcp import dispatch
from leancontext.runner import run_command
from leancontext.store import Store
from leancontext.policy import effective

PROJECT=Path(__file__).resolve().parents[1]
LAUNCHER=[sys.executable,str(PROJECT/'leancontext_launcher.py')]


class LowOverheadTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()/'project'
        self.root.mkdir()
        self.env={k:v for k,v in os.environ.items() if not k.startswith('LEANCONTEXT_')}
        self.env['XDG_CACHE_HOME']=str(self.root.parent/'old-cache')

    def test_default_wrapper_no_mcp_and_short_instruction(self):
        report=setup_project(self.root,'both',LAUNCHER,profile='balanced')
        self.assertEqual(report['integration'],'wrapper-only')
        self.assertFalse((self.root/'.mcp.json').exists())
        self.assertFalse((self.root/'.codex/config.toml').exists())
        self.assertFalse((self.root/'.claude/settings.local.json').exists())
        for name in ('AGENTS.md','CLAUDE.md'):
            block=(self.root/name).read_text()
            self.assertIn('Use native read/search/edit tools and short commands.',block)
            self.assertNotIn('Prefer the read-only LeanContext MCP',block)
            self.assertLess(len(block),1000)
        status=inspect_project(self.root,LAUNCHER)
        self.assertEqual(status['agents']['codex']['mcp'],'disabled')
        self.assertEqual(status['agents']['claude']['status'],'configured')
        self.assertFalse(setup_project(self.root,'both',LAUNCHER,profile='balanced')['changed'])

    def test_upgrade_removes_only_managed_integration_and_keeps_old_cache(self):
        with patch.dict(os.environ,self.env,clear=True):
            setup_project(self.root,'both',LAUNCHER,profile='balanced',mcp=True,hooks=True,cache_location='global')
            old=Store(self.root)
            ref=old.save('previous evidence')
            c=self.root/'.codex/config.toml'
            with c.open('a') as f:
                f.write('\n[mcp_servers.other]\ncommand="keep"\n')
            m=self.root/'.mcp.json'
            data=json.loads(m.read_text())
            data['mcpServers']['other']={'command':'keep'}
            m.write_text(json.dumps(data))
            h=self.root/'.claude/settings.local.json'
            data=json.loads(h.read_text())
            data['permissions']={'deny':['Bash(rm *)']}
            h.write_text(json.dumps(data))
            dry=setup_project(self.root,'both',LAUNCHER,mcp=False,hooks=False,dry_run=True)
            self.assertTrue(dry['changed'])
            self.assertIn('leancontext',tomllib.loads(c.read_text())['mcp_servers'])
            applied=setup_project(self.root,'both',LAUNCHER,mcp=False,hooks=False)
            self.assertIn(str(old.base),'\n'.join(applied['notes']))
            self.assertEqual(tomllib.loads(c.read_text())['mcp_servers'],{'other':{'command':'keep'}})
            self.assertEqual(json.loads(m.read_text())['mcpServers'],{'other':{'command':'keep'}})
            self.assertEqual(json.loads(h.read_text())['permissions'],{'deny':['Bash(rm *)']})
            self.assertEqual(json.loads(h.read_text())['hooks']['PostToolUse'],[])
            self.assertEqual(Store(self.root,old.base).read(ref),'previous evidence')
            self.assertEqual(Store(self.root).base,self.root/'.leancontext/state')
            self.assertEqual(effective(self.root)['profile'],'balanced')

    @unittest.skipUnless(shutil.which('git'),'Git required')
    def test_workspace_cache_is_ignored_and_explicit_override_preserved(self):
        subprocess.run(['git','init','-q',str(self.root)],check=True)
        with patch.dict(os.environ,self.env,clear=True):
            setup_project(self.root,'codex',LAUNCHER,profile='balanced')
            store=Store(self.root)
            self.assertEqual(store.base,self.root/'.leancontext/state')
            result=run_command([sys.executable,'-c','print("progress "*2000)'],store=store)
            self.assertEqual(result.exit_code,0)
            path=store._path(result.stdout_ref,'.gz')
            ignored=subprocess.run(['git','-C',str(self.root),'check-ignore','-q',str(path)])
            self.assertEqual(ignored.returncode,0)
            listing=subprocess.check_output(['git','-C',str(self.root),'ls-files','--others','--exclude-standard'],text=True)
            self.assertNotIn('.leancontext/state/',listing)
            with patch.dict(os.environ,{'LEANCONTEXT_CACHE_HOME':str(self.root.parent/'override')}):
                self.assertTrue(Store(self.root).base.is_relative_to(self.root.parent/'override'))
            self.assertEqual(Store(self.root,self.root.parent/'explicit').base,self.root.parent/'explicit')
            subprocess.run(['git','-C',str(self.root),'add','-f',str(path)],check=True)
            with self.assertRaisesRegex(ValueError,'already tracked'):
                setup_project(self.root,'codex',LAUNCHER)

    def test_mcp_clamps_and_returns_continuation_instead_of_rejection(self):
        store=Store(self.root,self.root.parent/'state')
        (self.root/'large.py').write_text(''.join(f'v{i} = "{i:04d}" + "'+'x'*90+'"\n' for i in range(400)))
        for requested in (15000,26000):
            response=dispatch({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{
                'name':'context','arguments':{'op':'read','path':'large.py','max_chars':requested}}},store)
            result=response['result']
            self.assertFalse(result.get('isError',False),result)
            text=result['content'][0]['text']
            self.assertIn('max_chars clamped to 12000',text)
            self.assertIn('next_start=',text)
            self.assertLessEqual(len(text),12000)
        tools=dispatch({'jsonrpc':'2.0','id':1,'method':'tools/list'},store)['result']['tools']
        self.assertNotIn('maximum',tools[0]['inputSchema']['properties']['max_chars'])
        self.assertIn('Prefer native source tools',tools[0]['description'])

    def test_balanced_retains_distinct_representatives(self):
        store=Store(self.root,self.root.parent/'state')
        output=''.join(f'a{i}.c:1:2: error: distinct error {i}\n'+'  '+str(i)+'x'*240+'\n' for i in range(16))
        argv=[sys.executable,'-c',f'import sys; print({output!r}); sys.exit(1)']
        default=run_command(argv,store=store,profile='balanced',strategy='compiler',max_chars=1200)
        progressive=run_command(argv,store=store,profile='balanced',strategy='compiler',max_chars=1200,progressive=True)
        self.assertEqual(default.exit_code,1)
        self.assertEqual(default.diagnostic_count,16)
        self.assertEqual(default.deferred_groups,())
        self.assertTrue(progressive.deferred_groups)
        self.assertIn('distinct error 15',default.text)
        self.assertIn('Recall only missing evidence',default.text)
        self.assertEqual(store.read_bytes(default.stdout_ref),store.read_bytes(progressive.stdout_ref))

    def test_balanced_small_stdout_preserved_without_cli_added_newline(self):
        setup_project(self.root,'codex',LAUNCHER,profile='balanced')
        env={**self.env,'PYTHONPATH':str(PROJECT)}
        code='import os; os.write(1,b"x"*1000)'
        child=subprocess.run([sys.executable,'-m','leancontext','run','--',sys.executable,'-c',code],
                             cwd=self.root,env=env,capture_output=True,timeout=30)
        self.assertEqual(child.returncode,0,child.stderr)
        self.assertEqual(child.stdout,b'x'*1000)
