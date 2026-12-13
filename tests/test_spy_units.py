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
        # A later filing repeats the earlier figures, independently of these sums.
        net_reported = {2007: 84_480_264, 2008: 282_095_213, 2024: 81_800_000, 2025: -6_200_000,
                        2026: 49_450_000}
        opening = 431_250_096
        totals = [0, 0, 0]
        for year, _, *values in rows:
            sold, reinvested, redeemed, closing = (int(v.replace(",", "")) for v in values)
            with self.subTest(year=year):
                self.assertEqual(sold % 50_000, 0)
                self.assertEqual(redeemed % 50_000, 0)
                self.assertEqual(opening + sold + reinvested - redeemed, closing)
                if int(year) >= 2011:
                    self.assertEqual(reinvested, 0)
                if int(year) >= 2010:
                    self.assertEqual(closing % 50_000, 32_116)
                if int(year) in net_reported:
                    self.assertEqual(closing - opening, net_reported[int(year)])
            totals[0] += sold
            totals[1] += reinvested
            totals[2] += redeemed
            opening = closing
        self.assertEqual(totals, [47_211_750_000, 332_020, 46_572_900_000])
        self.assertEqual(opening, 1_070_432_116)
