from decimal import Decimal
from unittest import TestCase

from quantlab.coverage_conflicts import _intervals, _severity


class ConflictTests(TestCase):
    def inspect(self, raw, adjusted, cash=None, split=None):
        days = ["2024-12-31", "2025-01-02"]
        bars = [dict(date=day,close=c,adjusted_close=a) for day,c,a in zip(days,raw,adjusted)]
        dividends = [dict(date=days[1],currency="CAD",unadjustedValue=cash)] if cash else []
        splits = [dict(date=days[1],split=split)] if split else []
        return _intervals(days,"CAD",bars,dividends,splits,len(dividends)+len(splits))

    def test_cash_factor_and_sign(self):
        row, = self.inspect([100,99],[90,99],cash=10)
        self.assertEqual(row["matches"],["prior_close_factor"])
        self.assertEqual(row["kind"],"cash")
        self.assertEqual(row["gap_bp"],-100)
        self.assertEqual(row["factor_gap_bp"],0)
        self.assertEqual(row["severity"],"over_10_to_100")

    def test_split_without_adjustment(self):
        row, = self.inspect([100,50],[100,50],split="2/1")
        self.assertEqual(row["matches"],["unchanged_raw_return"])
        self.assertEqual(row["kind"],"split")
        self.assertEqual(row["gap_bp"],5000)
        self.assertEqual(self.inspect([100,50],[50,50],split="2/1"),[])

    def test_tolerance_and_other_session(self):
        self.assertEqual(self.inspect([10000,10001],[10000,10000]),[])
        row, = self.inspect([10000,10010],[10000,10000])
        self.assertEqual(row["kind"],"other")
        self.assertEqual(row["matches"],[])
        self.assertEqual(row["severity"],"over_1_to_10")
        self.assertEqual(_severity(Decimal("100.00001")),"over_100")

    def test_ex_close_factor_only(self):
        # Q/P times Q/(Q-D) = .8 times 80/72 = 8/9.
        row, = self.inspect([100,80],[90,80],cash=8)
        self.assertEqual(row["matches"],["ex_close_factor"])
        self.assertEqual(row["ex_factor_gap_bp"],0)
        self.assertLess(row["factor_gap_bp"],-1)

    def test_ambiguous_and_nonpositive_bases(self):
        row, = self.inspect([100,100],[90,100],cash=10)
        self.assertEqual(row["matches"],["prior_close_factor","ex_close_factor"])
        row, = self.inspect([100,10],[90,100],cash=10)
        self.assertIsNone(row["ex_factor_gap_bp"])
        self.assertNotIn("ex_close_factor",row["matches"])
        row, = self.inspect([100,50],[100,50],split="2/1")
        self.assertIsNone(row["ex_factor_gap_bp"])
