"""Independent P27.3 numerical and information-boundary checks."""

from decimal import Context, Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

import numpy as np

from quantlab import multi_weights as fit, strategy_walk
from quantlab.codec import json_bytes


def fixture(days, shock=None):
    panel = {s: [] for s in ("SPY", "BIL", "GLD", "EFA")}
    with localcontext(Context(prec=60)):
        for i, day in enumerate(days):
            a = (i * 7) % 13 - 6
            prices = dict(SPY=100 + a, GLD=100 + (i % 3) - 1, BIL=100,
                          EFA=100 + a + (i % 5) - 2 + (40 if day == shock else 0))
            for symbol, rows in panel.items():
                value = D(prices[symbol]) if i else D(100)
                change = value / D(rows[-1]["close"]) - 1 if i else None
                rows.append(dict(date=day, close=str(value), total_index=str(value / 100),
                                 total_return=str(change) if i else None,
                                 cash="0" if i else None, split="1" if i else None))
    return panel


class MultiWeightsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = strategy_walk.sessions()
        cls.panel = fixture(cls.days)
        cls.orders = fit.decisions(cls.panel)

    def test_all_months_independently_from_raw_closes(self):
        symbols = ["EFA", "GLD", "SPY"]
        fills = [i for i, d in enumerate(self.days)
                 if d >= "2020-01-01" and d[:7] != self.days[i-1][:7]]
        self.assertEqual(len(self.orders), 72)
        for i, order in zip(fills, self.orders, strict=True):
            self.assertEqual((order["start"], order["signal_date"], order["fill_date"]),
                             (self.days[i-252], self.days[i-1], self.days[i]))
            prices = np.array([[float(r["close"]) for r in self.panel[s][i-253:i]] for s in symbols])
            sample = np.cov(prices[:, 1:] / prices[:, :-1] - 1, ddof=1)
            cov = .8 * sample + .2 * np.diag(sample.diagonal())
            self.assertEqual(set(order["weights"]), {"equal", "inverse", "parity"})
            self.assertEqual(order["weights"].keys(), order["risk_shares"].keys())
            for method, mandate in order["weights"].items():
                self.assertEqual(set(mandate), set(self.panel))
                self.assertEqual(D(mandate["BIL"]), D(".20"))
                self.assertEqual(sum(map(D, mandate.values())), 1)
                w = np.array([float(mandate[s]) for s in symbols])
                self.assertTrue(np.all(w > 0))
                if method == "equal":
                    np.testing.assert_allclose(w, .8/3, atol=1e-13, rtol=0)
                if method == "inverse":
                    inverse = sample.diagonal() ** -.5
                    np.testing.assert_allclose(w, .8 * inverse / inverse.sum(), atol=1e-13, rtol=0)
                risk = order["risk_shares"][method]
                self.assertEqual(set(risk), set(symbols))
                self.assertEqual(sum(map(D, risk.values())), 1)
                expected = w * (cov @ w) / (w @ cov @ w)
                np.testing.assert_allclose([float(risk[s]) for s in symbols], expected, atol=1e-12, rtol=0)
                if method == "parity":
                    np.testing.assert_allclose(expected, 1/3, atol=1e-12, rtol=0)

    def test_fill_close_never_enters_current_target(self):
        fill = self.orders[26]["fill_date"]
        changed = fit.decisions(fixture(self.days, shock=fill))
        self.assertEqual(changed[:27], self.orders[:27])
        self.assertNotEqual(changed[27], self.orders[27])
        self.assertEqual(changed[-1], self.orders[-1])

    def test_raw_audit_rejects_stale_window_and_wrong_shares(self):
        from quantlab import multi_audit

        multi_audit.targets(self.panel, self.orders)
        with patch.dict(self.orders[0], start=self.days[0]), self.assertRaisesRegex(ValueError, "interval"):
            multi_audit.targets(self.panel, self.orders)
        with patch.dict(self.orders[0]["risk_shares"]["inverse"], GLD="0"), self.assertRaisesRegex(ValueError, "risk"):
            multi_audit.targets(self.panel, self.orders)

    def test_input_order_and_caller_precision_do_not_change_receipt(self):
        with localcontext(prec=5, rounding=ROUND_DOWN):
            again = fit.decisions(dict(reversed(list(self.panel.items()))))
        self.assertEqual(json_bytes(again), json_bytes(self.orders))

    def test_missing_data_and_invalid_chain(self):
        for broken in (None, {}, dict(SPY=[], BIL=[]), dict(self.panel, SPY=self.panel["SPY"][:-1]),
                       dict(self.panel, EFA=self.panel["BIL"])):
            with self.assertRaises(ValueError):
                fit.decisions(broken)
        with patch.dict(self.panel["SPY"][1300], total_return="55"):
            with self.assertRaisesRegex(ValueError, "return"):
                fit.decisions(self.panel)

    def test_two_assets_and_incorrect_solver(self):
        # Two perfectly collinear sleeves still have a positive definite
        # shrunk covariance. Parity must equal inverse volatility here.
        moves = [D("0.01"), D("-0.01")] * 126
        columns = [moves, [3*x for x in moves]]
        w, shares = fit._fit(["GLD", "SPY"], columns)
        self.assertEqual(w["inverse"], w["parity"])
        self.assertEqual(D(w["parity"]["GLD"]), D(".6"))
        self.assertEqual(D(shares["parity"]["SPY"]), D(".5"))
        with patch.object(fit, "_parity", return_value=[D(1), D(1)]):
            with self.assertRaisesRegex(ValueError, "contributions"):
                fit._fit(["GLD", "SPY"], columns)
        with self.assertRaisesRegex(ValueError, "Zero variance"):
            fit._fit(["GLD", "SPY"], [moves, [D(".0005")] * 252])
