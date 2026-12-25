from pathlib import Path
import tempfile
import unittest

from quantlab.gold_bangkok import DAYS, chain
from quantlab.gold_combined import snapshot
from quantlab.gold_exchange_days import annual
from quantlab.gold_scan import scan


class Recovery(unittest.TestCase):
    def test_venue_specific(self):
        self.assertEqual([len(annual(y, "US")) for y in range(2014, 2021)],
                         [252, 252, 252, 251, 251, 252, 253])
        self.assertNotIn("2018-12-05", annual(2018, "US"))
        self.assertIn("2020-11-27", annual(2020, "US"))
        self.assertEqual(len(annual(2020, "AU")), 255)
        self.assertIn("2020-07-03", annual(2020, "AU"))
        with self.assertRaises(ValueError):
            annual(2019, "AU")

    def test_no_synthetic_bridge(self):
        bars = {d: dict(open=10, low=9, high=12, close=10, adjusted_close=10, volume=5)
                for d in DAYS}
        ends = (10, 10, 5)*2
        self.assertEqual(chain(bars, ends), [0]*4)
        self.assertFalse(chain(bars, None))
        self.assertFalse(chain(bars, (10, 10, 5, 10, 10, 4)))
        for change in (dict(volume=0), dict(adjusted_close=11), dict(high=9),
                       dict(close=float("nan"))):
            self.assertFalse(chain({**bars, DAYS[1]: {**bars[DAYS[1]], **change}}, ends))
        del bars[DAYS[2]]
        self.assertFalse(chain(bars, ends))

    def test_pinned_overlay_only(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)/"returns.csv"
            p.write_text("forged")
            with self.assertRaises(ValueError):
                snapshot("stamp", p)
            with self.assertRaises(ValueError):
                scan(None, None, combined=p)

    def test_supplement_cannot_sell_outgoing_position(self):
        from quantlab.gold_lab import leg
        result = leg({1: [(1, "OLD", 1)], 2: [(2, "NEW", 1)]}, "momentum_63",
                     dict(count=1, estimate=False), dict(days=DAYS, last={"1": 4}),
                     [1, 2], 3, {1: {1: (0, 1)}, 2: {2: (0, 1), 3: (0, 1)}}, {},
                     mark_returns={(1, 2): .02})
        self.assertEqual(result["blocker"]["code"], "OLD")
        self.assertEqual(result["blocker"]["kind"], "execution")
