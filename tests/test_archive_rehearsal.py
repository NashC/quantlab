import json
from pathlib import Path
from runpy import run_path
from unittest import TestCase


class ArchiveRehearsalTests(TestCase):
    def test_synthetic_capacity_and_repeatability(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "archive_rehearsal.py"
        rehearse = run_path(str(script))["rehearse"]
        first, second = rehearse(), rehearse()
        json.dumps(first, allow_nan=False)
        self.assertEqual(first["kind"], "synthetic_engine_rehearsal")
        self.assertFalse(first["research_authorized"])
        self.assertEqual(first["columns"], 1000)
        self.assertEqual((first["start"], first["end"]), ("2021-01-04", "2025-12-31"))
        for report in (first, second):
            for name, count in (("equal", 0), ("momentum", 20)):
                run = report["runs"][name]
                self.assertGreaterEqual(run.pop("engine_seconds"), 0)
                self.assertEqual(run["settings"]["top_n"], count)
                self.assertEqual(run["fills"], 60)
                self.assertGreater(run["accounts"]["strategy"]["cost"], 0)
        self.assertEqual(first, second)
        accounts = first["runs"]["momentum"]["accounts"]
        self.assertNotEqual(accounts["strategy"], accounts["reset"])
