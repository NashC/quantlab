from decimal import Decimal as D
import unittest

from quantlab import blend_orders, chrono_orders, dynamic_walk, history_accounts
from quantlab.explore_multi import UNIVERSE


class ChronoOrdersTests(unittest.TestCase):
    def setUp(self):
        days = history_accounts.sessions()
        self.fills = [day for i,day in enumerate(days) if not i or day[:7] != days[i-1][:7]]
        names = sorted(set(UNIVERSE)-{"BIL"})
        self.schedules = {}
        for i,key in enumerate(chrono_orders.CANDIDATES):
            picks = {"BIL", *names[i:i+4]}
            self.schedules[key] = {d:{s:D(".2") if s in picks else D(0) for s in UNIVERSE} for d in self.fills}
        self.schedules.update(blend_orders.build(self.schedules))
        target = {s:D(w) for s,w in dynamic_walk.controls()["equal"].items()}
        self.schedules["equal"] = dict.fromkeys(self.fills, target)
        self.choices = [
            dict(year=y, start=next(d for d in days if d.startswith(str(y-3))),
                 through=next(d for d in reversed(days) if d.startswith(str(y-1))),
                 winner="relative_105", scores=dict.fromkeys(reversed(chrono_orders.CANDIDATES), ".2"))
            for y in range(2011, 2026)]

    def test_training_then_all_twelve_months_and_future_invariance(self):
        before = chrono_orders.build(self.schedules, self.choices)
        self.choices[-1]["winner"] = "relative_147"
        self.choices[-1]["scores"]["relative_147"] = ".21"
        after = chrono_orders.build(self.schedules, self.choices)
        self.assertEqual(len(after), 216)
        for i,d in enumerate(self.fills):
            key = "blend" if i < 36 else "relative_105" if i < 204 else "relative_147"
            self.assertEqual(after[d], self.schedules[key][d])
            self.assertEqual(after[d] == before[d], i < 204)

    def test_rejects_leakage_bad_score_and_tie_break(self):
        for change in (dict(through=self.fills[36]),dict(start=self.fills[1]),dict(year=2012),
                       dict(winner="relative_126"),dict(scores=dict.fromkeys(chrono_orders.CANDIDATES,"NaN"))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                chrono_orders.build(self.schedules, [dict(self.choices[0], **change), *self.choices[1:]])

    def test_rejects_substituted_warmup(self):
        self.schedules["blend"][self.fills[0]] = self.schedules["relative_147"][self.fills[0]]
        with self.assertRaisesRegex(ValueError, "Different P34"):
            chrono_orders.build(self.schedules, self.choices)
