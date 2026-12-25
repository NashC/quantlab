import tempfile
import unittest
from pathlib import Path

from quantlab.gold_calendar_trials import audit, catalog, PARENT
from quantlab.gold_exchange_days import annual


class CalendarTrials(unittest.TestCase):
    def test_short_days_and_full_closures(self):
        self.assertIn("2019-12-24", annual(2019, "MC"))
        self.assertNotIn("2019-12-26", annual(2019, "MC"))
        self.assertIn("2020-12-31", annual(2020, "MC"))
        self.assertNotIn("2020-12-31", annual(2020, "XETRA"))
        self.assertNotIn("2020-06-01", annual(2020, "XETRA"))

    def test_tampering_or_wrong_execution_release(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path/"BK-trials.json").write_text("[]")
            for parent in (PARENT, "older"):
                with self.assertRaises(ValueError):
                    catalog(path, parent)

    def test_reconcile_marks_and_reject_untraded_sale(self):
        days = ["prior", "first", "interior", "last"]
        selected = {1: [(k, str(k), 3) for k in range(3)]}
        tape = {k: {1: (0, 10), 3: (.02, 10)} for k in range(3)}
        marks = {(k, 2): .01 for k in tape}
        result = dict(orders={"first": dict(signal="prior", ids={str(k): str(k) for k in tape})},
                      values={str(k): {0: 0, 1: .01, 2: .02} for k in tape}, events=[],
                      used_marks=[(k, str(k), 2) for k in tape])
        def check():
            return audit(result, selected, [1], 3, tape, days, marks)
        self.assertEqual(check()["holding_checks"], 6)
        result["orders"]["first"]["ids"]["4"] = "extra"
        with self.assertRaises(ValueError):
            check()
        del result["orders"]["first"]["ids"]["4"]
        result["orders"]["last"] = result["orders"]["first"]
        with self.assertRaises(ValueError):
            check()
        del result["orders"]["last"]
        result["values"]["1"][2] = .04
        with self.assertRaises(ValueError):
            check()
        result["values"]["1"][2] = .02
        result["orders"]["interior"] = dict(signal="first", ids=result["orders"]["first"]["ids"])
        with self.assertRaisesRegex(ValueError, "traded entry or sale"):
            audit(result, selected, [1, 2], 3, tape, days, marks)
