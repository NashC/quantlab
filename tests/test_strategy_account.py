"""P19 closing fills, warm-up, reinvestment and independent audit."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import research_engine
from quantlab.strategy_account import ledger

DATES = ("2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08")


def panel():
    def rows(prices, levels, changes, equity):
        return [dict(date=day, close=prices[i], total_index=levels[i], total_return=changes[i],
                     cash=None if not i else "5" if equity and i == 3 else "0",
                     split=None if not i else "2" if equity and i == 2 else "1")
                for i, day in enumerate(DATES)]

    return {
        "SPY": rows(["50", "100", "50", "50", "100"], ["1", "2", "2", "2.2", "4.4"],
                    [None, "1", "0", "0.1", "1"], True),
        "BIL": rows(["100", "100", "100", "100", "110"], ["1", "1", "1", "1", "1.1"],
                    [None, "0", "0", "0", "0.1"], False),
    }


class StrategyAccountTests(unittest.TestCase):
    def test_warmup_split_cash_and_full_liquidation_at_close(self):
        entry, split, switch, end = ledger(panel(), {DATES[1]: D(1), DATES[3]: D(0)})
        self.assertEqual([r["action"] for r in (entry, split, switch, end)],
                         ["entry", "hold", "rebalance", "hold"])
        rate = D("0.0005")
        initial = D(10000) / (1 + rate)
        self.assertAlmostEqual(D(entry["wealth_usd"]), initial)
        self.assertAlmostEqual(D(entry["cost_usd"]), initial * rate)
        self.assertEqual(D(split["net_return"]), 0)
        # The old position earns the dividend before the switch. The sale
        # costs 5 bp and remaining dollars fund BIL plus its own 5 bp fee.
        sale = initial * D("1.1")
        purchase = sale * (1 - rate) / (1 + rate)
        self.assertAlmostEqual(D(switch["sleeves"]["SPY"]["trade_usd"]), -sale)
        self.assertAlmostEqual(D(switch["sleeves"]["BIL"]["trade_usd"]), purchase)
        self.assertAlmostEqual(D(switch["cost_usd"]), rate * (sale + purchase))
        self.assertAlmostEqual(D(end["wealth_usd"]), purchase * D("1.1"))
        self.assertEqual(D(end["cost_usd"]), 0)

    def test_entry_does_not_earn_same_day_cash_or_warmup(self):
        entry, end = ledger(panel(), {DATES[3]: D(1)})
        self.assertEqual(D(entry["gross_return"]), 0)
        self.assertEqual(D(end["net_return"]), 1)

    def test_same_target_resets_drift_and_is_context_independent(self):
        targets = {DATES[1]: D(".8"), DATES[3]: D(".8")}
        rows = ledger(panel(), targets)
        self.assertEqual(D(rows[2]["sleeves"]["SPY"]["weight"]), D(".8"))
        self.assertLess(D(rows[2]["sleeves"]["SPY"]["trade_usd"]), 0)
        with localcontext(prec=6, rounding=ROUND_DOWN):
            self.assertEqual(rows, ledger(panel(), dict(reversed(targets.items()))))

    def test_passive_matches_shared_engine_and_future_fills_cannot_change_history(self):
        spec = dict(weights={"BIL": "0.2", "SPY": "0.8"}, frequency="buy_and_hold")
        config = dict(schema=1, portfolios={"control": spec}, benchmark="control", rolling_sessions=1,
                      stress=[], starting_cash_usd="10000", fee_bp="5", slippage_bp="0")
        baseline = research_engine.simulate(panel(), config)["ledgers"]["control"]
        self.assertEqual(ledger(panel(), {DATES[0]: D(".8")}), baseline)
        switched = ledger(panel(), {DATES[0]: D(".8"), DATES[4]: D("0")})
        self.assertEqual(switched[:-1], baseline[:-1])

    def test_reject_invalid_fills_or_panel_even_in_warmup(self):
        for targets in ({}, None, {"2026-01-03": D(0)}, {DATES[1]: D(0), DATES[2]: D(-1)},
                        {DATES[0]: D("sNaN")}, {DATES[2]: 0.5}, {DATES[1]: D("1.01")}):
            with self.subTest(targets=targets), self.assertRaises(ValueError):
                ledger(panel(), targets)
        data = panel()
        data["SPY"][0]["close"] = "40"
        for invalid in (data, {"SPY": panel()["SPY"]}, dict(panel(), QQQ=[])):
            with self.assertRaises(ValueError):
                ledger(invalid, {DATES[3]: D(1)})

    def test_independent_audit_detects_corrupt_fills(self):
        original = research_engine._entry

        def broken(*args):
            row = original(*args)
            if row["action"] == "rebalance":
                row["fees_usd"] = "0"
            return row

        with patch.object(research_engine, "_entry", broken), self.assertRaisesRegex(ValueError, "reconciliation"):
            ledger(panel(), {DATES[1]: D(0), DATES[2]: D(".8")})
