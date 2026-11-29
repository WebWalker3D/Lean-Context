from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

from leancontext.budget import TokenBudget
from leancontext.runner import run_command
from leancontext.store import Store
from leancontext.mcp import context_action, render_context


class BudgetTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = Store(self.root,self.root/'state')

    def test_heuristic_is_explicit_and_signed_target_is_validated(self):
        budget = TokenBudget(64)
        text, result = budget.finish('😀'*100)
        self.assertIn('estimate',result['method'])
        self.assertTrue(result['target_exceeded'])
        self.assertIn('Token target 64 exceeded',text)
        self.assertEqual(TokenBudget().finish('x'),('x',None))
        for bad in (0,True,-1,100001):
            with self.assertRaises(ValueError):
                TokenBudget(bad)

    def test_named_encoding_counts_complete_final_text(self):
        class Fake:
            def encode_ordinary(self,text):
                return list(text)
        with patch('leancontext.budget._encoding',return_value=Fake()):
            budget = TokenBudget(64,'o200k_base')
            text, result = budget.finish('a'*70)
            self.assertEqual(result['tokens'],len(text))
            self.assertEqual(result['method'],'exact o200k_base BPE')

    def test_adaptive_and_token_rendering_run_command_once(self):
        code = ('from pathlib import Path; p=Path("counter"); '
                'p.write_text(str(int(p.read_text())+1) if p.exists() else "1"); '
                'print("progress "*2000)')
        result = run_command([sys.executable,'-c',code],store=self.store,adaptive=True,token_budget=400)
        self.assertEqual((self.root/'counter').read_text(),'1')
        self.assertEqual(result.exit_code,0)
        self.assertEqual(result.token_measurement['target'],400)
        self.assertGreater(len(self.store.read_bytes(result.stdout_ref)),15000)

    def test_adaptive_semantic_target_retains_all_ids(self):
        compiler = ''.join(f'a{i}.c:1:2: error: missing {i}\n' for i in range(30))
        result = run_command([sys.executable,'-c',f'print({compiler!r})'],store=self.store,
                             strategy='compiler',adaptive=True,token_budget=64,max_chars=1200)
        self.assertEqual(result.diagnostic_count,30)
        self.assertIn('D30',result.text)
        self.assertTrue(result.token_measurement['target_exceeded'])

    def test_context_budget_preserves_read_continuation(self):
        (self.root/'a.py').write_text('line = "'+'x'*80+'"\n'+'print(line)\n'*200)
        args = {'op':'read','path':'a.py','token_budget':100,'adaptive':True}
        obj = context_action(self.store,args)
        text, metadata = render_context(self.store,args,obj)
        self.assertIn('next_start=',text)
        self.assertEqual(metadata['token_measurement']['target'],100)
