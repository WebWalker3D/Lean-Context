"""Diagnostic report layout regressions found by the v0.5.1 frontier benchmark.

Agents pipe test output through `tail` because pytest prints its summary
last; the failure index must survive that. Parametrized siblings that differ
only in values must not repeat identical source context.
"""
from pathlib import Path
import tempfile
import unittest

from leancontext.compact import compact
from leancontext.store import Store


def _failure(param, raw, got, want):
    return [f'_____________________ test_round[{param}] _____________________', '',
            f"raw = '{raw}', expected = '{want}'", '',
            '    @pytest.mark.parametrize("raw,expected", [',
            '        ("1.005", "1.01"), ("1.015", "1.02"), ("2.675", "2.68"),',
            '    ])',
            '    def test_round(raw, expected):',
            '>       assert Money(raw).to_decimal() == Decimal(expected)',
            f"E       AssertionError: assert Decimal('{got}') == Decimal('{want}')",
            f"E        +  where Decimal('{got}') = to_decimal()", '',
            'tests/test_money.py:14: AssertionError']


def parametrized_output():
    lines = ['============================= test session starts ==============================',
             'collected 40 items', '',
             'tests/test_money.py FFF' + '.' * 36 + 'F' + ' [100%]', '',
             '=================================== FAILURES ===================================']
    lines += _failure('1.005-1.01', '1.005', '1.00', '1.01')
    lines += _failure('1.015-1.02', '1.015', '1.01', '1.02')
    lines += _failure('2.675-2.68', '2.675', '2.67', '2.68')
    lines += ['_____________________ test_tax _____________________', '',
              '    def test_tax():', '>       assert tax_for("CA") == 5', 'E       assert 4 == 5',
              "E        +  where 4 = tax_for('CA')", '', 'tests/test_tax.py:7: AssertionError',
              '=========================== short test summary info ============================']
    lines += [f'FAILED tests/test_money.py::test_round[{p}] - AssertionError: assert ...'
              for p in ('1.005-1.01', '1.015-1.02', '2.675-2.68')]
    lines += ['FAILED tests/test_tax.py::test_tax - assert 4 == 5',
              '========================= 4 failed, 36 passed in 0.10s =========================']
    return '\n'.join(lines) + '\n'


class ReportLayoutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.view = compact(parametrized_output(), store=Store(root, root / 'state'), max_chars=6000)
        self.text = self.view.text

    def test_index_summary_and_reference_follow_the_traces(self):
        self.assertEqual(self.view.strategy, 'pytest-failures')
        tail = self.text.splitlines()[-12:]
        joined = '\n'.join(tail)
        for ident in ('test_round[1.005-1.01]', 'test_round[1.015-1.02]', 'test_round[2.675-2.68]',
                      'test_tax.py::test_tax'):
            self.assertIn(ident, joined, 'failure index must survive `| tail`')
        self.assertIn('4 failed, 36 passed', joined)
        self.assertIn('recall-many', joined)
        self.assertLess(self.text.rfind('tests/test_tax.py:7: AssertionError'),
                        self.text.find('Failure/error index'))
        self.assertTrue(self.text.startswith('[LeanContext pytest-failures;'))

    def test_parametrized_siblings_share_context_but_keep_every_distinct_line(self):
        self.assertEqual(self.text.count('@pytest.mark.parametrize("raw,expected", ['), 1)
        self.assertEqual(self.text.count('>       assert Money(raw).to_decimal() == Decimal(expected)'), 1)
        for got, want, raw in (('1.00', '1.01', '1.005'), ('1.01', '1.02', '1.015'), ('2.67', '2.68', '2.675')):
            self.assertIn(f"E       AssertionError: assert Decimal('{got}') == Decimal('{want}')", self.text)
            self.assertIn(f"raw = '{raw}', expected = '{want}'", self.text)
        self.assertIn('same frames and source as G1', self.text)
        # The unrelated failure keeps its complete trace.
        self.assertIn('>       assert tax_for("CA") == 5', self.text)


if __name__ == '__main__':
    unittest.main()
