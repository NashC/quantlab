"""Synthetic P27.4 checks for entry, stress boundaries and future data isolation."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import json
from math import prod
import unittest
from unittest.mock import patch

from quantlab import multi_stress, strategy_account, strategy_walk
from quantlab.codec import digest, json_bytes
from test_strategy_walk import fixture


class MultiStressTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = [d for d in strategy_walk.sessions() if d >= "2020-01-01"]
        cls.ledgers = cls.accounts()
        with localcontext(prec=6, rounding=ROUND_DOWN):
            cls.results = multi_stress.evaluate(cls.ledgers, "0")
        cls.account = cls.results["accounts"]["equal"]

    @classmethod
    def accounts(cls, slip="0", final_price=150):
        panel = fixture(cls.days)
        # Both stress periods have losses on their very first session.
        changes = {"2021-12-31": 200, "2022-01-03": 100, "2023-01-03": 200,
                   "2025-04-01": 150, "2025-12-31": final_price}
        previous = 100
        for row in panel["SPY"][1:]:
            price = changes.get(row["date"], previous)
            row.update(close=str(price), total_index=str(D(price) / 100),
                       total_return=str(D(price) / previous - 1))
            previous = price
        # Single active sleeve isolates the known path despite monthly resets.
        targets = {d: D(1) for i, d in enumerate(cls.days) if not i or cls.days[i-1][:7] != d[:7]}
        monthly = strategy_account.ledger(panel, targets, slippage_bp=slip)
        passive = strategy_account.ledger(panel, {cls.days[0]: D(1)}, slippage_bp=slip)
        return dict(equal=monthly, inverse=monthly, parity=monthly, benchmark=monthly, passive=passive)

    def test_daily_recheck_catches_rolling_and_stress_errors(self):
        from quantlab import multi_audit

        rows = self.ledgers["equal"]
        multi_audit.account(rows, self.account)
        with patch.dict(self.account["rolling"][55], total_return="9"), self.assertRaisesRegex(ValueError, "rolling"):
            multi_audit.account(rows, self.account)
        with patch.dict(self.account["stress"][1], max_drawdown="0"), self.assertRaisesRegex(ValueError, "stress"):
            multi_audit.account(rows, self.account)

    def test_entry_cost_and_recovery(self):
        self.assertEqual(self.results["cost_bp"], 5)
        self.assertEqual(self.results, json.loads(json.dumps(self.results)))
        self.assertEqual(self.account["ledger_sha256"], digest(json_bytes(self.ledgers["equal"])))
        self.assertEqual(self.account["peak"], "2021-12-31")
        self.assertEqual(self.account["trough"], "2022-01-03")
        self.assertEqual(self.account["recovery"], "2023-01-03")
        self.assertAlmostEqual(D(self.account["max_drawdown"]), D(".5"))
        expensive = multi_stress.evaluate(self.accounts("10"), "10")
        self.assertEqual(expensive["cost_bp"], 15)
        for bp, summary in [(5, self.account), (15, expensive["accounts"]["equal"])]:
            entry = D(10000) / (1 + D(bp)/10000)
            self.assertAlmostEqual(D(summary["cost_usd"]), D(10000) - entry)
            self.assertAlmostEqual(D(summary["ending_wealth_usd"]), entry * D("1.5"))
            first = summary["stress"][0]
            self.assertEqual((first["start"], first["through"]), ("2020-01-02", "2020-03-31"))
            self.assertAlmostEqual(D(first["total_return"]), entry / 10000 - 1)
            self.assertAlmostEqual(D(first["max_drawdown"]), 1 - entry / 10000)

    def test_first_day_stress_loss_and_previous_closing_peak(self):
        _, year, quarter = self.account["stress"]
        self.assertEqual((year["start"], year["through"]), ("2022-01-03", "2022-12-30"))
        self.assertEqual((quarter["start"], quarter["through"]), ("2025-04-01", "2025-06-30"))
        for window, drop in ((year, ".5"), (quarter, ".25")):
            self.assertAlmostEqual(D(window["total_return"]), -D(drop))
            self.assertAlmostEqual(D(window["max_drawdown"]), D(drop))

    def test_rolling_matches_direct_net_return_products(self):
        rows = self.ledgers["equal"]
        windows = self.account["rolling"]
        self.assertEqual([w["through"] for w in windows], self.days[251:])
        with localcontext(prec=75):
            factors = [1 + D(row["net_return"]) for row in rows]
            for i, window in enumerate(windows):
                net = prod(factors[i:i+252]) - 1
                self.assertLess(abs(D(window["total_return"]) - net), D("1e-40"))
        self.assertLess(D(windows[0]["total_return"]), 0)
        self.assertEqual(D(windows[1]["total_return"]), 0)
        # There were 251 sessions from the January loss to year-end 2022.
        # Every 252-mark window spanning that drop also has the prior
        # doubling or the January 2023 recovery. The later 25% drop wins.
        self.assertEqual(self.days.index("2023-01-03") - self.days.index("2022-01-03"), 251)
        self.assertAlmostEqual(D(self.account["worst_rolling_return"]), D("-.25"))
        end = self.days.index(self.account["worst_rolling_through"])
        self.assertEqual(self.account["worst_rolling_start"], self.days[end - 251])

    def test_future_price_only_changes_final_window(self):
        changed = multi_stress.evaluate(self.accounts(final_price=75), "0")["accounts"]["equal"]
        self.assertEqual(changed["stress"], self.account["stress"])
        self.assertEqual(changed["rolling"][:-1], self.account["rolling"][:-1])
        self.assertNotEqual(changed["rolling"][-1], self.account["rolling"][-1])
        self.assertIsNone(changed["recovery"])

    def test_malformed_inputs(self):
        for invalid in ("10", "-1", 0):
            with self.assertRaises(ValueError):
                multi_stress.evaluate(self.ledgers, invalid)
        for changed in (dict(extra=[]), dict(equal=self.ledgers["equal"][1:])):
            with self.assertRaises(ValueError):
                multi_stress.evaluate(dict(self.ledgers, **changed), "0")
        for changes in (dict(date="2020-01-08"), dict(action="entry"), dict(net_return="1"),
                        dict(turnover="1"), dict(fees_usd="2"), dict(drawdown="0"), dict(close_utc="bad")):
            with self.subTest(changes=changes), patch.dict(self.ledgers["equal"][1], changes):
                with self.assertRaises(ValueError):
                    multi_stress.evaluate(self.ledgers, "0")
