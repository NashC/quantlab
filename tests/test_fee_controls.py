from decimal import Decimal as D
import unittest

from quantlab import fee_controls, history_accounts


class FeeControlsTests(unittest.TestCase):
    def setUp(self):
        days = history_accounts.sessions()
        self.fills = [d for i, d in enumerate(days) if not i or d[:7] != days[i-1][:7]]
        self.panel = {k: [dict(date=d, total_index="100") for d in days]
                      for k in "BIL AGG TLT LQD TIP HYG MBB SHY BIV BSV".split()}
        self.orders = {d: dict(dict.fromkeys(self.panel, D(0)), TLT=D(".6"), BIL=D(".4"))
                       for d in self.fills}

    def test_monthly_and_band_use_original_targets(self):
        self.orders[self.fills[1]].update(TLT=D(".8"), BIL=D(".2"))
        result = fee_controls.build(self.panel, self.orders)
        self.assertEqual(set(result), {"monthly", "selective", "agg", "equal", "fixed"})
        self.assertEqual(result["monthly"], (self.orders, set(self.fills)))
        self.assertEqual(result["selective"], (self.orders, set(self.fills[:3])))

    def test_quarterly_controls(self):
        result = fee_controls.build(self.panel, self.orders)
        for name in ("agg", "equal", "fixed"):
            schedule, resets = result[name]
            self.assertEqual(resets, set(self.fills[::3]))
            self.assertEqual(len(resets), 72)
            self.assertEqual(set(schedule), set(self.fills))
            for w in schedule.values():
                self.assertEqual(set(w), set(self.panel))
                self.assertTrue(all(isinstance(x, D) for x in w.values()))
                self.assertEqual(sum(w.values()), D(1))
                self.assertEqual(w["BIL"], D(".3" if name == "fixed" else ".2"))
                if name == "agg":
                    self.assertEqual(w["AGG"], D(".8"))
                    self.assertTrue(all(w[k] == 0 for k in set(w) - {"BIL", "AGG"}))
                else:
                    risky = [w[k] for k in w if k != "BIL"]
                    self.assertLessEqual(max(risky)-min(risky), D("1e-24"))

    def test_reject_substitution_and_missing_month(self):
        with self.assertRaisesRegex(ValueError, "universe"):
            fee_controls.build(dict(self.panel, EXTRA=[]), self.orders)
        del self.orders[self.fills[1]]
        with self.assertRaisesRegex(ValueError, "monthly"):
            fee_controls.build(self.panel, self.orders)
