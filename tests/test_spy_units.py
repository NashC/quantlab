"""Reconcile the published annual SPY unit counts independently of price feeds."""
import re
import unittest
from pathlib import Path


class SpyUnitsTest(unittest.TestCase):
    def test_reported_balances_follow_reported_activity(self):
        report = Path(__file__).resolve().parents[1] / "P12_ISSUER.md"
        rows = re.findall(
            r"^\| \[(\d{4})\]\(https://www\.sec\.gov/Archives/edgar/data/884394/([^)]+)\)"
            r" \| ([\d,]+) \| ([\d,]+) \| ([\d,]+) \| ([\d,]+) \|$",
            report.read_text(encoding="utf-8"), re.MULTILINE,
        )
        self.assertEqual([int(row[0]) for row in rows], list(range(2007, 2027)))
        self.assertEqual(len({row[1] for row in rows}), len(rows))
        opening = 431_250_096
        totals = [0, 0, 0]
        for year, _, *values in rows:
            sold, reinvested, redeemed, closing = (int(v.replace(",", "")) for v in values)
            with self.subTest(year=year):
                self.assertEqual(opening + sold + reinvested - redeemed, closing)
            totals[0] += sold
            totals[1] += reinvested
            totals[2] += redeemed
            opening = closing
        self.assertEqual(totals, [47_211_750_000, 332_020, 46_572_900_000])
        self.assertEqual(opening, 1_070_432_116)
