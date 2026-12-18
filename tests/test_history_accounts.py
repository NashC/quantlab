"""P29.2 continuous history, reset timing and raw-term reconciliation."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import equity_mix, history_accounts
from quantlab.explore_multi import UNIVERSE


class HistoryAccountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = history_accounts.sessions()
        cls.targets = equity_mix.targets()
        flat = [dict(date=day, close="100", total_index="1", cash="0" if i else None,
                     split="1" if i else None, total_return="0" if i else None)
                for i, day in enumerate(cls.days)]
        cls.panel = {s: [r.copy() for r in flat] for s in UNIVERSE}
        # An earlier split changes the share count. The first 2020 close pays
        # GLD holders $1 per new share and doubles an already overweight SPY.
        for row in cls.panel["GLD"]:
            if row["date"] >= "2015-06-01":
                row.update(close="50", split="2" if row["date"] == "2015-06-01" else "1")
            if row["date"] >= "2020-01-02":
                row.update(total_index="1.02")
            if row["date"] == "2020-01-02":
                row.update(cash="1", total_return="0.02")
        for row in cls.panel["SPY"]:
            if row["date"] == "2019-12-31":
                row.update(close="200", total_index="2", total_return="1")
            if row["date"] >= "2020-01-02":
                row.update(close="400", total_index="4", total_return="1" if row["date"] == "2020-01-02" else "0")

    def test_continuous_holdings_and_post_cost_resets(self):
        with localcontext(prec=5, rounding=ROUND_DOWN):
            ledgers = history_accounts.evaluate(self.panel, self.targets, "10", self.days)
        self.assertEqual(ledgers.keys(), self.targets.keys())
        fills = [d for i, d in enumerate(self.days) if i == 0 or d[:7] != self.days[i-1][:7]]
        self.assertEqual(len(fills), 216)
        for key, rows in ledgers.items():
            self.assertEqual([r["date"] for r in rows], self.days)
            self.assertEqual([r["date"] for r in rows if r["action"] != "hold"],
                             fills[:1] if key == "passive" else fills)
            self.assertEqual(rows[-1]["action"], "hold")

        rate = D(".0015")
        entry = D(10000) / (1 + rate)
        rows = ledgers["spy_50"]
        i = self.days.index("2020-01-02")
        self.assertAlmostEqual(D(rows[0]["wealth_usd"]), entry)
        self.assertAlmostEqual(D(rows[i-1]["sleeves"]["SPY"]["weight"]), D(2) / 3)
        self.assertAlmostEqual(D(rows[i]["sleeves"]["SPY"]["marked_usd"]), 2 * entry)
        self.assertAlmostEqual(D(rows[i]["sleeves"]["SPY"]["weight"]), D(".5"))
        # SPY is the sole sale. At 50%, the post-cost net cancels out
        # of absolute trades, leaving twice the marked SPY minus gross.
        gross = D("2.501") * entry
        traded = 4 * entry - gross
        self.assertAlmostEqual(D(rows[i]["traded_usd"]), traded)
        self.assertAlmostEqual(D(rows[-1]["wealth_usd"]), gross - traded * rate)
        self.assertAlmostEqual(D(ledgers["passive"][-1]["wealth_usd"]), D("3.4") * entry)

    def test_reject_incomplete_or_changed_inputs(self):
        for days in (self.days[1:], self.days[:-1], self.days[:50] + self.days[51:]):
            with self.assertRaisesRegex(ValueError, "calendar"):
                history_accounts.evaluate(self.panel, self.targets, "0", days)
        for panel, slip in ((dict(self.panel, QQQ=[]), "0"), (self.panel, "5"),
                            (dict(self.panel, SPY=self.panel["SPY"][1:]), "0")):
            with self.assertRaises(ValueError):
                history_accounts.evaluate(panel, self.targets, slip, self.days)
        with patch.dict(self.targets["spy_40"], BIL="0.21", SPY="0.39"), self.assertRaises(ValueError):
            history_accounts.evaluate(self.panel, self.targets, "0", self.days)
        with patch.dict(self.panel["AGG"][0], cash="1"), self.assertRaisesRegex(ValueError, "Opening record"):
            history_accounts.evaluate(self.panel, self.targets, "0", self.days)

    def test_raw_term_audit_rejects_erased_position(self):
        engine = history_accounts.research_engine
        entry = engine._entry

        def corrupt(*args):
            row = entry(*args)
            if row["date"] == "2008-01-03":
                row["sleeves"]["BIL"]["after_usd"] = "0"
            return row

        with patch.object(engine, "_entry", side_effect=corrupt), self.assertRaisesRegex(ValueError, "reconciliation"):
            history_accounts.evaluate(self.panel, self.targets, "0", self.days)
