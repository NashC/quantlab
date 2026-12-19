"""Synthetic P30 cross-asset rankings, exact rounding and raw-event checks."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import dynamic_relative, history_accounts
from quantlab.explore_multi import UNIVERSE


class RelativeMomentumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = history_accounts.sessions()[:127]

    def window(self, n):
        return {s: [dict(date=day, close="100", total_index="2", cash="0", split="1")
                    for day in self.days[:n+1]] for s in reversed(UNIVERSE)}

    def test_losers_still_fund_four_positions_and_bills_never_compete(self):
        for n in (63, 126):
            panel = self.window(n)
            for s, rows in panel.items():
                price = {"SPY": 99, "GLD": 95, "EEM": 92, "VNQ": 91, "BIL": 120}.get(s, 90)
                rows[-1].update(close=str(price), total_index=str(D(price) / 50))
            result = dynamic_relative.signal(panel, n)
            self.assertEqual(result["selected"], ["SPY", "GLD", "EEM", "VNQ"])
            self.assertEqual(result["scores"].keys(), set(UNIVERSE) - {"BIL"})
            self.assertEqual(D(result["scores"]["VNQ"]), D("-.09"))
            self.assertEqual(result["weights"], {s: "0.2" if s in ("BIL", "SPY", "GLD", "EEM", "VNQ")
                                                 else "0" for s in UNIVERSE})

    def test_split_and_cash_reinvestment_exclude_opening_actions(self):
        panel = self.window(126)
        panel["VNQ"][0]["cash"] = "8"
        panel["VNQ"][-3].update(close="50", split="2")
        panel["VNQ"][-2].update(close="50", cash="1", total_index="2.04")
        panel["VNQ"][-1].update(close="55", total_index="2.244")
        result = dynamic_relative.signal(panel, 126)
        self.assertEqual(result["selected"], ["VNQ", "AGG", "DBC", "EEM"])
        self.assertEqual(D(result["scores"]["VNQ"]), D(".122"))
        # The shorter window excludes a return only earned before its opening.
        panel["SPY"][0].update(close="50", total_index="1")
        self.assertEqual(dynamic_relative.signal(panel, 126)["selected"][0], "SPY")
        short = {s: rows[-64:] for s, rows in panel.items()}
        self.assertEqual(dynamic_relative.signal(short, 63), result)

    def test_half_even_and_alphabetical_cutoff(self):
        window = self.window(63)
        for symbol, tick in (("SPY", 3), ("VNQ", 5), ("TLT", 1), ("TIP", 1)):
            price = 100 + D(tick) * D("5e-11")
            window[symbol][-1].update(close=str(price), total_index=str(price / 50))
        with localcontext(prec=4, rounding=ROUND_DOWN):
            result = dynamic_relative.signal(window, 63)
        self.assertEqual(result["selected"], ["SPY", "VNQ", "AGG", "DBC"])
        self.assertEqual(result["scores"]["SPY"], "0.000000000002")
        self.assertEqual(result["scores"]["TIP"], "0.000000000000")

    def test_reject_bad_window_and_offsetting_corruption(self):
        panel = self.window(63)
        for lookback in (126, 42, True, 63.0):
            with self.assertRaises(ValueError):
                dynamic_relative.signal(panel, lookback)
        for changes in (dict(total_index="2.1"), dict(split="0"), dict(close="50"), dict(cash="1"),
                        dict(date=self.days[2]), dict(total_index="NaN")):
            with patch.dict(panel["SPY"][3], changes), self.assertRaises(ValueError):
                dynamic_relative.signal(panel, 63)
        panel.pop("BIL")
        with self.assertRaises(ValueError):
            dynamic_relative.signal(panel, 63)
