import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from leancontext.symbols import inspect_symbols
from leancontext.store import Store
from leancontext.mcp import context_action


class SymbolIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = Store(self.root, self.root/'state')

    def write(self, path, text):
        p = self.root/path
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(text, encoding='utf-8')

    def test_definition_call_import_and_test_in_one_response(self):
        self.write('a.py','from pathlib import Path\n\ndef target(x):\n    return x+1\n')
        self.write('b.py','from a import target\n\ndef caller():\n    return target(1)\n')
        self.write('tests/test_a.py','from a import target\n\ndef test_target():\n    assert target(1)==2\n')
        report = inspect_symbols(self.store,'target',indexed=True)
        text = report['text']
        self.assertIn('a.py:3: def target(x):', text)
        self.assertIn('a.py:4:     return x+1', text)
        self.assertIn('b.py:4:     return target(1)', text)
        self.assertIn('tests/test_a.py:4:', text)
        self.assertIn('[test candidate]', text)
        self.assertIn('a.py:1: from pathlib import Path', text)
        self.assertGreaterEqual(report['scope']['parsed'],3)
        second = inspect_symbols(self.store,'target',indexed=True)
        self.assertGreaterEqual(second['scope']['reused'],3)
        self.assertEqual(second['scope']['parsed'],0)

    def test_edit_delete_ignored_and_private_cache_not_used_as_source(self):
        self.write('a.py','def target():\n    return 1\n')
        self.write('secret/.env','target = secret\n')
        self.write('.gitignore','ignored.py\n')
        self.write('ignored.py','def target(): pass\n')
        first = inspect_symbols(self.store,'target',indexed=True)
        self.assertNotIn('ignored.py:',first['text'])
        self.assertNotIn('.env:',first['text'])
        self.write('a.py','def other():\n    return 2\n')
        second = inspect_symbols(self.store,'target',indexed=True)
        self.assertEqual(second['candidate_count'],0)
        self.assertGreater(second['scope']['parsed'],0)
        (self.root/'a.py').unlink()
        self.assertEqual(inspect_symbols(self.store,'target',indexed=True)['candidate_count'],0)

    def test_pagination_and_lexical_candidate(self):
        for i in range(5):
            self.write(f'{i}.ts','export function target() { return 1; }\n')
        after = None
        observed = set()
        for _ in range(5):
            page = inspect_symbols(self.store,'target',glob='*.ts',after=after,page_files=2,indexed=True)
            observed.update(m['path'] for m in page['matches'])
            after = page['next_after']
            if after is None:
                break
        self.assertEqual(observed,{f'{i}.ts' for i in range(5)})
        self.assertIsNone(after)
        refreshed = context_action(self.store,{'op':'index','glob':'*.ts','page_files':5})
        self.assertEqual(refreshed['scope']['reused'],5)

    def test_corrupt_cache_rebuilt(self):
        self.write('a.py','def target(): pass\n')
        inspect_symbols(self.store,'target',indexed=True)
        for f in (self.store.base/'symbol-index-v1').glob('*.json'):
            f.write_text('{"version":1,"rows":null}')
        report = inspect_symbols(self.store,'target',indexed=True)
        self.assertGreater(report['candidate_count'],0)
        self.assertGreater(report['scope']['parsed'],0)

    def test_invalid_symbols_and_paths(self):
        for symbol in ('', 'target.*', 'a.b'):
            with self.assertRaises(ValueError):
                inspect_symbols(self.store,symbol)
        with self.assertRaises(ValueError):
            inspect_symbols(self.store,'target',after='../escape')
