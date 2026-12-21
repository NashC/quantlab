import argparse
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quantlab import archive_readiness as ar, world_quality
from quantlab.codec import digest
from test_coverage_delta import snapshot


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"snapshot"
        self.out = self.path.with_name("inventory")
        self.report, self.rows = snapshot(7)

    def write(self):
        world_quality.write_snapshot(self.path, self.report, self.rows, replace=True)

    def test_search_does_not_change_population_or_score(self):
        self.write()
        whole = ar.inventory(self.path)
        self.assertEqual(whole["matched"], 3)
        for query, expected in [(" a ", 1), (" screened ", 3), ("missing_session", 2),
                                ("candidate", 1), ("xyz", 0)]:
            view = ar.inventory(self.path, query)
            self.assertEqual(view["matched"], expected)
            self.assertEqual(view["normalized_source_sha256"], whole["normalized_source_sha256"])
            self.assertEqual(view["horizons"], whole["horizons"])
            self.assertEqual(view["qualification"], "not_checked")
            self.assertFalse(view["research_authorized"])
        self.assertEqual([r["code"] for r in ar.inventory(self.path, " b ")["listings"]], ["B"])

    def test_unknown_review_and_block_have_distinct_outcomes(self):
        for state in ("PARTIAL", "UNTOUCHED", "REVIEW", "BLOCK"):
            self.report["screens"] = {"SCREENED": 2, state: 1}
            for row in self.rows:
                if row["code"] == "C":
                    row["status"] = state
            self.write()
            result = ar.inventory(self.path)
            for window in result["horizons"].values():
                counts = window["outcomes"]
                self.assertEqual(sum(counts.values()), 3)
                self.assertEqual(counts[{"BLOCK":"blocked","REVIEW":"review"}.get(state,"unknown")], 1)
                self.assertEqual(counts["candidate"], 1)

    def test_reject_bad_totals_even_for_unmatched_query(self):
        self.report["funds"] += 1
        self.write()
        with self.assertRaises(ValueError):
            ar.inventory(self.path, "none")
        self.path.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            ar.inventory(self.path)

    def test_command_publishes_exclusively(self):
        self.write()
        parser = argparse.ArgumentParser()
        ar.arguments(parser.add_subparsers())
        args = parser.parse_args(["archive-readiness","--snapshot",str(self.path),"--out",str(self.out)])
        with redirect_stdout(StringIO()) as out:
            ar.run(args)
        self.assertEqual(json.loads(out.getvalue())["sha256"], digest(self.out.read_bytes()))
        self.assertEqual(self.out.stat().st_mode & 0o077, 0)
        with self.assertRaises(FileExistsError):
            ar.run(args)
