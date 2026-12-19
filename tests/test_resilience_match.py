from decimal import Decimal as D
import unittest

from quantlab import resilience_match as match


class ExposureTests(unittest.TestCase):
    def test_drift_and_terminal_mark(self):
        days = ["2008-01-02", "2008-01-03", "2008-02-01", "2008-02-04"]
        def row(spy):
            return dict(sleeves={s: dict(weight=str(spy if s == "SPY" else 1-spy if s == "BIL" else 0))
                                 for s in match.UNIVERSE})
        rows = [row(D(".6")), row(D(".75")), row(D(".6")), row(D("0"))]
        goal = match.exposure(rows)
        self.assertEqual(goal["SPY"], D(".65"))
        panel = {s: [dict(total_index=v) for v in ([1,2,4,7] if s == "SPY" else [1]*4)] for s in goal}
        weights = match.match(panel, days, goal)
        self.assertAlmostEqual(weights["SPY"], D(".6"), places=10)
        self.assertEqual(sum(weights.values()), 1)
        self.assertEqual(D(match.check(goal, rows)), 0)
        with self.assertRaises(ValueError):
            match.check(goal, [row(D(".6"))]*4)
