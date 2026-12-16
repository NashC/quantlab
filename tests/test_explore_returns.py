"""Exploratory return reconciliation and an independent two-asset cash calculation."""

import unittest
from decimal import Decimal, localcontext

from quantlab.explore_returns import reconstruct
from quantlab.research_engine import simulate


def _terms():
    return [
        dict(date="2025-03-28", close="10", adjusted_close="10", cash=None, split=None),
        dict(date="2025-03-31", close="11", adjusted_close="12", cash="1", split="1"),
        dict(date="2025-04-01", close="11", adjusted_close="12", cash="0", split="1"),
    ]


class ExploreReturnsTests(unittest.TestCase):
    def test_ex_date_reinvestment_and_backward_discount(self):
        terms = _terms()
        reinvested, rows = reconstruct(terms)
        self.assertFalse(reinvested["blockers"])
        self.assertEqual(reinvested["convention_counts"]["reinvested"], 1)
        self.assertEqual(reinvested["cash_days"], 1)
        self.assertEqual([row["total_index"] for row in rows], ["1", "1.2", "1.2"])
        self.assertEqual([row["total_return"] for row in rows], [None, "0.2", "0"])

        # Back-adjust the opening 10 by the 1 distribution. The observed
        # gross return is 11/9, while the one-share economic growth is 12/10.
        for term, quote in zip(terms, ["9", "11", "11"], strict=True):
            term["adjusted_close"] = quote
        with localcontext(prec=4):
            diagnostic, backward_rows = reconstruct(terms)
        self.assertFalse(diagnostic["blockers"])
        self.assertTrue(diagnostic["warnings"])
        self.assertEqual(diagnostic["backward_only_dates"], ["2025-03-31"])
        self.assertEqual(diagnostic["worst_economic_gap"]["convention"], "backward")
        self.assertEqual(diagnostic["worst_residual"]["absolute_bp"], "0")
        self.assertEqual([r["total_index"] for r in backward_rows], ["1", "1.2", "1.2"])

    def test_exact_residual_threshold_and_no_partial_rows(self):
        terms = _terms()[:2]
        terms[1].update(cash="0", close="10", adjusted_close="10.001")
        report, rows = reconstruct(terms)
        self.assertEqual(Decimal(report["worst_residual"]["absolute_bp"]), 1)
        self.assertEqual(len(rows), 2)
        terms[1]["adjusted_close"] = "10.0010000000000001"
        report, rows = reconstruct(terms)
        self.assertEqual(rows, [])
        self.assertIn("2025-03-31", report["blockers"][0])
        self.assertGreater(Decimal(report["worst_residual"]["absolute_bp"]), 1)
        self.assertEqual(report["convention_counts"]["neither"], 1)

    def test_unexplained_cash_day_conflict_blocks_even_after_convergence(self):
        terms = _terms()
        terms[1]["adjusted_close"] = "11"
        # The terminal adjusted growth is 20%, equal to economic growth,
        # but the cash-day adjustment was missed and caught up one day later.
        report, rows = reconstruct(terms)
        self.assertEqual(rows, [])
        self.assertEqual(report["convention_counts"]["neither"], 2)
        self.assertIn("2025-03-31", report["blockers"][0])
        self.assertIn("2025-04-01", report["blockers"][1])
        self.assertEqual(report["worst_residual"]["date"], "2025-03-31")

    def test_conflicting_event_terms_and_invalid_fields(self):
        for index, change in [
            (0, {"cash": "0"}), (0, {"split": "1"}), (0, {"adjusted_close": "0"}),
            (1, {"cash": "-1"}), (1, {"cash": "10"}), (1, {"cash": None}),
            (1, {"split": "2"}), (2, {"split": "0"}), (2, {"close": "NaN"}),
            (2, {"date": "2025-04-02"}), (2, {"adjusted_close": "1e999"}),
        ]:
            with self.subTest(change=change):
                terms = _terms()
                terms[index].update(change)
                report, rows = reconstruct(terms)
                self.assertTrue(report["blockers"])
                self.assertFalse(rows)

    def test_drift_reverse_split_and_two_leg_reset(self):
        _, equity = reconstruct(_terms())
        terms = _terms()
        terms[1].update(close="10", adjusted_close="10", cash="0")
        terms[2].update(close="20", adjusted_close="10", split="0.5")
        report, reserve = reconstruct(terms)
        self.assertEqual(report["split_days"], 1)
        self.assertEqual(reserve[-1]["total_return"], "0")

        weights = {"A": "0.5", "B": "0.5"}
        config = dict(schema=1, starting_cash_usd="101", fee_bp="60", slippage_bp="40",
                      rolling_sessions=1, benchmark="hold", stress=[], portfolios={
                          "hold": dict(weights=weights, frequency="buy_and_hold"),
                          "reset": dict(weights=weights, frequency="quarterly"),
                      })
        ledgers = simulate({"A": equity, "B": reserve}, config)["ledgers"]
        entry, drift, reset = ledgers["reset"]
        # 101 covers 100 invested plus 1 in costs. Five shares of A grow to
        # 5 * (11 + 1) = 60. Five shares of B become 2.5 * 20 = 50.
        self.assertEqual(Decimal(entry["traded_usd"]), 100)
        self.assertEqual(Decimal(entry["cost_usd"]), 1)
        self.assertEqual(Decimal(drift["traded_usd"]), 0)
        self.assertEqual(Decimal(drift["sleeves"]["A"]["after_usd"]), 60)
        self.assertEqual(Decimal(reset["sleeves"]["B"]["marked_usd"]), 50)
        self.assertEqual(Decimal(ledgers["hold"][-1]["wealth_usd"]), 110)
        # Equalizing 60 and 50 trades 10 in total, costing 0.10. Each
        # sleeve ends with 54.95, so the sale funds both the buy and costs.
        self.assertEqual(reset["action"], "rebalance")
        self.assertEqual(Decimal(reset["sleeves"]["A"]["trade_usd"]), Decimal("-5.05"))
        self.assertEqual(Decimal(reset["sleeves"]["B"]["trade_usd"]), Decimal("4.95"))
        self.assertEqual(Decimal(reset["fees_usd"]), Decimal("0.06"))
        self.assertEqual(Decimal(reset["slippage_usd"]), Decimal("0.04"))
        self.assertEqual(Decimal(reset["wealth_usd"]), Decimal("109.90"))

    def test_path_drift_cannot_hide_inside_daily_tolerance_or_terminal_match(self):
        terms = _terms()
        terms.extend([dict(terms[-1], date="2025-04-02"), dict(terms[-1], date="2025-04-03")])
        for row, price in zip(terms[1:], ("10.0006", "10.0012", "10.0006", "10"), strict=True):
            row.update(close="10", cash="0", adjusted_close=price)
        report, rows = reconstruct(terms)
        self.assertFalse(rows)
        self.assertEqual(report["convention_counts"]["both"], 4)
        self.assertIn("2025-04-01", report["blockers"][0])
        self.assertEqual(report["matching_conventions"], [])
        for path in report["paths"].values():
            self.assertEqual(path["first_breach"]["test"], "path")
            self.assertEqual(Decimal(path["max_absolute_bp"]), Decimal("1.2"))
            self.assertEqual(Decimal(path["terminal_adjusted_minus_model_bp"]), 0)

    def test_conflicting_daily_conventions_cannot_be_mixed(self):
        terms = _terms()
        # First interval is exactly reinvested. Next is exactly backward discounted.
        terms[2].update(close="10", cash="2", adjusted_close="13.333333333333333333")
        report, rows = reconstruct(terms)
        self.assertFalse(rows)
        self.assertEqual(report["convention_counts"]["neither"], 0)
        self.assertEqual(report["backward_only_dates"], ["2025-04-01"])
        self.assertIn("no single adjustment convention", report["blockers"][0])
