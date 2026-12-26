import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab.gold_grid_monitor import record, summarize
from quantlab.gold_market_evidence import calendar_route, exit_route


class EvidenceTests(unittest.TestCase):
    def test_calendar_conflicts(self):
        self.assertEqual(calendar_route(True, 2, 0), "closure conflict")
        self.assertEqual(calendar_route(False, 0, 0), "calendar review")
        self.assertEqual(calendar_route(False, 100, 99), "peer activity")

    def test_no_automatic_settlement(self):
        terms = dict(code="X", last="2020-10-12", price=11, effective="2020-10-13", cash=12)
        args = ("US", "Common Stock", "USD", "X", "2020-10-12", 11)
        self.assertIn("needs settlement", exit_route(*args, terms))
        self.assertEqual(exit_route(*args, dict(terms, effective="2021-01-01")), "terms conflict")
        self.assertEqual(exit_route(*args, dict(terms, price=10)), "terms conflict")
        self.assertEqual(exit_route("TO", *args[1:], terms), "needs terms")

    def test_changes_even_with_unchanged_totals(self):
        rows = [dict(plan=dict(market=i), seconds=1, prepare=.5, complete=False,
                     reasons=["mark", None], accounts=[None, [1]]) for i in range(54)]
        grid = dict(trials=rows, release="fixed", requested=54, completed=0, first_failure={"mark":54}, blocked_legs={"mark":54})
        current = json.loads(json.dumps(grid))
        with TemporaryDirectory() as folder:
            current["trials"][0]["seconds"] = 2
            path = record(grid, current, Path(folder))
            self.assertEqual(json.loads(path.read_bytes())["changed"], [])
            current["trials"][0]["accounts"][1] = [2]
            with self.assertRaisesRegex(ValueError, "answers changed"):
                record(grid, current, Path(folder))
            self.assertEqual(len(list(Path(folder).glob("*.json"))), 2)
        with self.assertRaisesRegex(ValueError, "Failure totals"):
            summarize(dict(grid, blocked_legs={}))
        with self.assertRaisesRegex(ValueError, "Invalid timing"):
            summarize(dict(grid, trials=[dict(rows[0], prepare=2), *rows[1:]]))
        rows[0] = rows[1]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            summarize(grid)
