"""ETF rolling returns count intervals and distinguish censored drawdowns."""
import json
from datetime import date, timedelta
from unittest import TestCase

from quantlab.etf_rolling import summarize


class RollingTests(TestCase):
    days = [(date(2021,1,4) + timedelta(days=i)).isoformat() for i in range(254)]

    def test_returns_need_253_closes_and_strict_wins(self):
        values = [10000.]*252 + [9000., 11000.]
        market = [10000.]*252 + [9000., 10500.]
        short = summarize(self.days[:252],values[:252],market[:252])
        self.assertIsNone(short["worst_252"])
        self.assertIsNone(short["beat_rate"])
        self.assertIsNone(short["downside_capture"])
        result = summarize(self.days,values,market)
        json.dumps(result, allow_nan=False)
        self.assertAlmostEqual(result["worst_252"], -.1)
        self.assertEqual(result["worst_252_end"], self.days[252])
        self.assertEqual(result["beat_rate"], .5)
        self.assertEqual(result["window_count"], 2)

    def test_fee_peak_and_later_shorter_unrecovered_episode(self):
        result = summarize(self.days[:5],[9995,9900,10000,11000,10990],[9995]*5)
        self.assertEqual(result["peak"], "initial_cash")
        self.assertEqual(result["recovery"], self.days[2])
        self.assertEqual(result["underwater_sessions"], 2)
        self.assertTrue(result["unrecovered"])
        self.assertEqual(result["current_underwater_sessions"], 1)

    def test_longest_open_and_downside_capture(self):
        result = summarize(self.days[:5],[9900,10000,10100,10000,10500],
                           [10000,9000,9000,8100,9000])
        self.assertAlmostEqual(result["downside_capture"], (100/9900-100/10100)/-.2)
        self.assertEqual(result["down_sessions"], 2)
        result = summarize(self.days[:5],[9900,10000,10100,10000,10050],[10000]*5)
        self.assertEqual(result["peak"], self.days[2])
        self.assertEqual(result["underwater_sessions"], 2)
        self.assertIsNone(result["recovery"])
        self.assertTrue(result["unrecovered"])

    def test_validate_alignment_and_balances(self):
        for path in ([0,1], [1], [1,float("nan")], [1,float("inf")]):
            with self.assertRaises(ValueError):
                summarize(self.days[:2],path,[1,2])
        with self.assertRaises(ValueError):
            summarize(self.days[:2][::-1],[1,2],[1,2])
