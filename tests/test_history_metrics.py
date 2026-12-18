"""P29 continuing paths on synthetic prices with known entry and year boundaries."""

from datetime import date
from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import equity_mix, explore, history_metrics, strategy_account
from quantlab.codec import digest, json_bytes
from test_strategy_walk import fixture


class HistoryMetricsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = explore.sessions_for(date(2008, 1, 2), date(2025, 12, 31))
        panel = fixture(cls.days)
        changes = {"2008-09-15": 50, "2008-12-31": 100, "2009-01-02": 200, "2020-01-02": 150}
        price = 100
        for row in panel["SPY"][1:]:
            old = price
            price = changes.get(row["date"], price)
            row.update(close=str(price), total_index=str(D(price) / 100), total_return=str(D(price) / old - 1))
        fills = {d: D(1) for i, d in enumerate(cls.days) if not i or d[:7] != cls.days[i-1][:7]}
        # Reusing a single-sleeve path isolates the stress arithmetic and capture calendar.
        cls.rows = strategy_account.ledger(panel, fills, slippage_bp="10")
        cls.ledgers = dict.fromkeys(equity_mix.targets(), cls.rows)
        cls.ledgers["passive"] = strategy_account.ledger(panel, {cls.days[0]: D(1)}, slippage_bp="10")
        with localcontext(prec=5, rounding=ROUND_DOWN):
            cls.case = history_metrics.evaluate(cls.ledgers, "10", cls.days)
        cls.account = cls.case["accounts"]["spy_80"]

    def test_linked_entry_and_recovery(self):
        self.assertEqual(self.case["cost_bp"], 15)
        self.assertEqual(self.account["ledger_sha256"], digest(json_bytes(self.rows)))
        self.assertEqual([s["name"] for s in self.account["stress"]], ["2008", "2020 Q1", "2022", "2025 Q2"])
        year, quarter = self.account["stress"][:2]
        self.assertEqual((year["start"], year["through"]), ("2008-01-02", "2008-12-31"))
        entry = 1 / D("1.0015")
        self.assertAlmostEqual(D(year["total_return"]), entry - 1)
        self.assertAlmostEqual(D(year["max_drawdown"]), 1 - entry / 2)
        self.assertAlmostEqual(D(quarter["total_return"]), -D(".25"))
        self.assertAlmostEqual(D(self.account["ending_wealth_usd"]), entry * 15000)
        self.assertAlmostEqual(D(self.account["cost_usd"]), (1 - entry) * 10000)
        self.assertEqual([self.account[k] for k in ("peak", "trough", "recovery")],
                         ["initial_cash", "2008-09-15", "2009-01-02"])

    def test_capture_and_worst_interval(self):
        self.assertEqual([self.case[k] for k in ("up_months", "down_months", "flat_months")], [2, 3, 211])
        self.assertEqual(D(self.account["upside_capture"]), 1)
        self.assertEqual(D(self.account["downside_capture"]), 1)
        self.assertNotIn("rolling", self.account)
        # 2008 had 253 closes. Only the first window includes the initial fee
        # and the selloff without the gain on December 31.
        self.assertAlmostEqual(D(self.account["worst_rolling_return"]), D(".5") / D("1.0015") - 1)
        self.assertEqual(self.account["worst_rolling_start"], "2008-01-02")
        self.assertEqual(self.account["worst_rolling_through"], "2008-12-30")

    def test_reject_substituted_loss_episode_and_annual_growth(self):
        for field, value in (("peak", "2008-01-02"), ("trough", "2008-09-16"),
                             ("recovery", "2008-12-31"), ("cagr", "0")):
            with self.subTest(field=field), patch.dict(self.account, {field: value}), self.assertRaises(ValueError):
                history_metrics.audit_summary(self.rows, self.account)

    def test_changed_evidence(self):
        for changes in (dict(drawdown=".4"), dict(net_return=".2"), dict(action="hold")):
            with patch.dict(self.rows[0], changes), self.assertRaises(ValueError):
                history_metrics.evaluate(self.ledgers, "10", self.days)
        for days, slip in [(self.days[1:], "10"), (self.days, "15"), (self.days, "0")]:
            with self.assertRaises(ValueError):
                history_metrics.evaluate(self.ledgers, slip, days)
        with self.assertRaises(ValueError):
            history_metrics.evaluate(dict(self.ledgers, other=[]), "10", self.days)
