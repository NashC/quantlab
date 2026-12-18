"""P23.2 hand calculations and synthetic SPY/BIL account checks."""

import json
import unittest
from copy import deepcopy
from decimal import Decimal as D, ROUND_DOWN, localcontext

from quantlab.diagnostic_attribution import evaluate
from quantlab.strategy_account import ledger
from test_strategy_account import DATES, panel


def path():
    days = ("2024-12-30", "2024-12-31", "2025-01-02")

    def series(prices):
        return [dict(date=day, close=str(p), total_index=str(D(p) / 100),
                     cash="0" if i else None, split="1" if i else None,
                     total_return=str(D(p) / prices[i-1] - 1) if i else None)
                for i, (day, p) in enumerate(zip(days, prices, strict=True))]

    data = dict(SPY=series([100, 200, 100]), BIL=series([100, 110, 132]))
    base = ledger(data, {days[0]: D(0)}, fee_bp="0")
    recent = ledger(data, {days[0]: D(1), days[1]: D(".5")}, fee_bp="0")
    return base, recent


class AttributionTests(unittest.TestCase):
    def test_calendar_years_contribute_to_terminal_dollars(self):
        base, recent = path()
        report = evaluate(base, recent)
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual(D(report["mean_spy_weight_gap"]), D(".75"))
        self.assertEqual([r["year"] for r in report["years"]], ["2024", "2025"])
        # Dec 31 earns the old 100% SPY position. Its $9,000 edge grows
        # by 1.2 in BIL. Jan 2 earns a -70% spread on half of $20,000.
        for row, expected in zip([*report["years"], report["total"]],
                                 [(8100, 2700, 0, 10800), (-10500, 3500, 0, -7000),
                                  (-2400, 6200, 0, 3800)], strict=True):
            self.assertEqual(tuple(D(row[k]) for k in ("exposure_usd", "timing_usd", "fees_usd",
                                                       "difference_usd")), expected)

    def test_entry_cost_is_carried_to_the_end(self):
        orders = {DATES[0]: D(1)}
        base = ledger(panel(), orders, fee_bp="0")
        recent = ledger(panel(), orders, fee_bp="5", slippage_bp="10")
        # Both hold SPY through the split and dividend. The missing entry
        # dollars would have earned the full 4.4x growth.
        total = evaluate(base, recent)["total"]
        self.assertEqual(D(total["timing_usd"]), 0)
        self.assertEqual(D(total["exposure_usd"]), 0)
        self.assertAlmostEqual(D(total["fees_usd"]), -D("4.4") * D(recent[0]["cost_usd"]))
        self.assertAlmostEqual(D(total["fees_usd"]), D(total["difference_usd"]))

    def test_drift_slippage_and_future_baseline_costs(self):
        for slip in ("0", "10"):
            base = ledger(panel(), {DATES[0]: D(".25"), DATES[3]: D(1)}, slippage_bp=slip)
            recent = ledger(panel(), {DATES[0]: D(".75"), DATES[3]: D(0)}, slippage_bp=slip)
            result = evaluate(base, recent)
            with localcontext(prec=6, rounding=ROUND_DOWN):
                self.assertEqual(result, evaluate(base, recent))
            # SPY doubles before the split. Weights drift to 2/5 and 6/7.
            self.assertAlmostEqual(D(result["mean_spy_weight_gap"]),
                                   (D(".5") + 2 * (D(6)/7 - D(".4")) - 1) / 4)
            total = result["total"]
            self.assertAlmostEqual(D(total["difference_usd"]),
                                   D(recent[-1]["wealth_usd"]) - D(base[-1]["wealth_usd"]))
            # Express the baseline cost on the recent account's prior
            # capital. The final interval earns 2x on the baseline.
            equivalent = D(base[3]["cost_usd"]) * D(recent[2]["wealth_usd"]) / D(base[2]["wealth_usd"])
            self.assertAlmostEqual(D(total["fees_usd"]), 2 * (equivalent - D(recent[3]["cost_usd"])))
            self.assertTrue(all(D(x) == 0 for x in evaluate(base, base)["total"].values()))

    def test_reject_unpaired_and_corrupt_accounts(self):
        base, recent = path()
        for other in (None, [], recent[:-1], recent[::-1], [recent[0], *recent[:2]]):
            with self.assertRaises(ValueError):
                evaluate(base, other)
        for key, value in (("date", "2024-12-29"), ("net_return", "0.1"), ("wealth_usd", "10001"),
                           ("cost_usd", "1"), ("gross_return", "NaN"), ("slippage_usd", "1")):
            changed = deepcopy(recent)
            changed[0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                evaluate(base, changed)
        for key in ("total_index", "weight", "after_usd", "close"):
            changed = deepcopy(recent)
            changed[-1]["sleeves"]["SPY"][key] = "0.01"
            with self.subTest(key=key), self.assertRaises(ValueError):
                evaluate(base, changed)
        base[1]["net_return"] = recent[1]["net_return"] = "0"
        with self.assertRaises(ValueError):
            evaluate(base, recent)
