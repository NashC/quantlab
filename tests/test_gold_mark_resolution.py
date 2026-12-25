import unittest

from quantlab.gold_mark_resolution import classify
from quantlab.gold_calendar_trials import simulate


class MarkResolution(unittest.TestCase):
    def test_convention_alone_does_not_confirm_cash(self):
        self.assertEqual(classify(10, .63, 80.45, False), "cash scenario")
        self.assertEqual(classify(10, 36.047, 86.5, False), "large distribution review")
        self.assertEqual(classify(None, None, None, False), "absent")

    def test_first_blocker_has_security_id_and_does_not_change_rank(self):
        from datetime import date, timedelta
        days = ["2010-12-31"]+[str(date(2011, 1, 1)+timedelta(i)) for i in range(365)]
        directory = {k: dict(code=str(k), asset_class="Common Stock") for k in range(4)}
        data = {k: (dict.fromkeys(range(366), 10), dict.fromkeys(range(366), 0.)) for k in directory}
        eligible = {(day,k): (k/100,.01) for day in days[1:] if day.endswith("-01") for k in directory}
        strict = {(k,d) for k in directory for d in days}
        del data[3][1][2]
        row = next(simulate(days, data, eligible, directory, strict, diagnostics=True))
        self.assertEqual(row["blocker"]["id"], 3)
        self.assertEqual(row["blocker"]["day"], days[2])
        self.assertEqual(row["status"], "mark")
        self.assertNotIn("legs", row)
