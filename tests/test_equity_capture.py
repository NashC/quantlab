"""P28.4 synthetic matches, reversals, calendar boundaries and P27 replication."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import equity_capture, multi_stress, strategy_account, strategy_walk
from test_strategy_walk import fixture


class EquityCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = [d for d in strategy_walk.sessions() if d >= "2020-01-01"]
        cls.fills = [d for i, d in enumerate(cls.days) if i == 0 or d[:7] != cls.days[i-1][:7]]
        cls.base = cls.account(200, 150)
        cls.opposite = cls.account(50, 75)
        cls.hold = cls.account(200, 150, passive=True)
        cls.ledgers = {f"{s}_{n}": cls.opposite for s in ("spy", "broad") for n in range(40, 81, 10)}
        cls.ledgers.update(spy_80=cls.base, passive=cls.hold, equal=cls.opposite)
        with localcontext(prec=5, rounding=ROUND_DOWN):
            cls.case = equity_capture.evaluate(cls.ledgers, "0")

    @classmethod
    def account(cls, first, second, passive=False):
        data = fixture(cls.days)
        # February and New Year jumps occur on fill dates. December positions earn January's jump.
        changes = {"2020-01-31": first, "2020-02-03": 100, "2021-01-04": second, "2021-02-01": 100}
        prior = D(100)
        with localcontext(prec=65):
            for row in data["SPY"][1:]:
                close = D(changes.get(row["date"], prior))
                row.update(close=str(close), total_return=str(close / prior - 1), total_index=str(close / 100))
                prior = close
        targets = dict.fromkeys(cls.fills[:1] if passive else cls.fills, D(1))
        return strategy_account.ledger(data, targets)

    def test_entry_costs_and_reversals_across_year_end(self):
        self.assertEqual([self.case[k] for k in ("up_months", "down_months", "flat_months")], [2, 2, 68])
        base = self.case["accounts"]["spy_80"]
        self.assertEqual(D(base["upside_capture"]), 1)
        self.assertEqual(D(base["downside_capture"]), 1)
        opposite = self.case["accounts"]["broad_40"]
        with localcontext(prec=75):
            # Two up months have different reference returns. Ratio of sums differs from mean of ratios.
            entry = 1 / D("1.0005")
            expected_up = (entry / 2 - 1 - D(".25")) / (2 * entry - 1 + D(".5"))
            expected_down = (1 + D(1) / 3) / (-D(".5") - D(1) / 3)
            for label, value in (("upside_capture", expected_up), ("downside_capture", expected_down)):
                self.assertLess(abs(D(opposite[label]) - value), D("1e-40"))
            self.assertLess(abs(D(opposite["wealth_gap_usd"])), D("1e-40"))
            self.assertLess(D(opposite["drawdown_relief"]), 0)
            self.assertLess(abs(D(opposite["drawdown_relief"]) - (entry / 2 - D(".5"))), D("1e-40"))

    def test_no_down_or_up_months_and_inclusive_flat_tolerance(self):
        def summary():
            return dict(ending_wealth_usd="10000", max_drawdown="0.1")

        for direction, present, absent in ((1, "upside", "downside"), (-1, "downside", "upside")):
            accounts = dict(spy_80=summary(), equal=summary())
            counts = equity_capture._compare(accounts, {
                "spy_80": [D("1e-40"), D("-1e-40"), D(0), D(".01") * direction],
                "equal": [D(100), D(-1), D(4), D(".02") * direction],
            })
            self.assertEqual(counts["flat_months"], 3)
            self.assertIsNone(accounts["equal"][absent + "_capture"])
            self.assertEqual(D(accounts["equal"][present + "_capture"]), 2)

    def test_independent_audit_rejects_misclassified_months_and_wrong_gaps(self):
        equity_capture.audit(self.case, self.ledgers)
        with patch.dict(self.case, up_months=3, down_months=1), self.assertRaisesRegex(ValueError, "counts"):
            equity_capture.audit(self.case, self.ledgers)
        for field in ("upside_capture", "downside_capture", "wealth_gap_usd", "drawdown_relief"):
            with self.subTest(field=field), patch.dict(self.case["accounts"]["spy_40"], {field: "23"}):
                with self.assertRaisesRegex(ValueError, "audit mismatch"):
                    equity_capture.audit(self.case, self.ledgers)

    def test_control_statistics_reproduce_p27(self):
        original = multi_stress.evaluate(dict(benchmark=self.base, equal=self.opposite, passive=self.hold,
                                              inverse=self.opposite, parity=self.base), "0")
        for key in ("spy_80", "equal", "passive"):
            p27 = original["accounts"]["benchmark" if key == "spy_80" else key]
            p28 = self.case["accounts"][key]
            self.assertEqual(p27, {k: p28[k] for k in p27})

    def test_malformed_and_incomplete_inputs(self):
        for slip in ("5", "10", 0):
            with self.assertRaises(ValueError):
                equity_capture.evaluate(self.ledgers, slip)
        incomplete = self.ledgers.copy()
        incomplete.pop("spy_50")
        with self.assertRaises(ValueError):
            equity_capture.evaluate(incomplete, "0")
        for damage in (dict(net_return=".4"), dict(action="rebalance"), dict(date="2020-01-31")):
            with patch.dict(self.opposite[1], damage), self.assertRaises(ValueError):
                equity_capture.evaluate(self.ledgers, "0")
