"""Verify the read-only qualification screen against small pinned captures."""
import json
import unittest

import duckdb
import archive_screen
import historian
import test_historian_db as fixtures


class ScreenTests(unittest.TestCase):
    def setUp(self):
        a = self.archive = fixtures.ArchiveTests()
        self.addCleanup(a.doCleanups)
        a.setUp()
        for name, price, when in (("older", 100, "2024-01-06"), ("newer", 101, "2024-01-07")):
            a.capture(name, "2024-01-02", price)
            item = a.report["batches"][name]
            m = json.loads((a.path / "snapshots" / item["snapshots"][0]).read_bytes())
            files = m["sources"][0]["files"]
            receipt = json.loads((a.path / "objects" / files["receipt.json"]).read_bytes())
            receipt["completed"] = when + "T12:00:00Z"
            files["receipt.json"] = a.put(receipt)
            m["issues"] = []
            m["funds"]["AAA"] = dict(status="PASS", actions="EODHD reported", cash_diagnostics={},
                evidence=dict(receipt_review=False, flagged_responses=[]), validation=dict(flags=[]),
                coverage=dict(status="PASS", missing_sessions=0, gaps=[]))
            item["snapshots"] = [a.put(m, "snapshots")]
        historian.build(a.path, a.report, a.dest)
        self.db = self.enterContext(duckdb.connect(str(a.dest)))

    def screen(self):
        return archive_screen.screen(self.db, self.archive.path)

    def test_overlap_reports_revisions_and_never_approves(self):
        result = self.screen()
        self.assertFalse(result["research_authorized"])
        f = result["funds"]["AAA.US"]
        self.assertEqual(f["status"], "BLOCKED")
        self.assertEqual(f["snapshot"], self.archive.report["batches"]["newer"]["snapshots"][0])
        self.assertEqual(f["comparisons"][0]["raw_changes"], 1)
        self.assertEqual(f["comparisons"][0]["adjusted_changes"], 1)
        self.assertIn("revisions", f["blockers"][0])

    def test_derived_views_and_metadata_are_verified(self):
        self.db.execute("CREATE TEMP TABLE original_inventory AS SELECT * FROM inventory")
        for sql, reason in [
            ("CREATE OR REPLACE VIEW selected_prices AS SELECT * FROM prices WHERE false", "selection"),
            ("""CREATE OR REPLACE VIEW selected_prices AS SELECT p.*, c.check_status,c.research_authorized
                FROM prices p JOIN captures c USING(snapshot,ticker) WHERE false""", "selection"),
            ("CREATE OR REPLACE VIEW longest_capture AS SELECT * FROM inventory WHERE batch='older'", "selection"),
            ("CREATE OR REPLACE VIEW inventory AS SELECT * FROM original_inventory WHERE batch='newer'", "selection"),
            ("UPDATE captures SET quality_json='{}'", "metadata"),
            ("UPDATE endpoints SET requested_through='2030-01-01'", "accounting"),
            ("UPDATE captures SET research_authorized=true", "capture"),
        ]:
            with self.subTest(sql=sql):
                self.db.execute("BEGIN")
                try:
                    self.db.execute(sql)
                    with self.assertRaisesRegex(ValueError, reason):
                        self.screen()
                finally:
                    self.db.execute("ROLLBACK")

    def test_hash_check_includes_normalized_objects_without_splits(self):
        key = self.archive.report["batches"]["older"]["snapshots"][0]
        m = json.loads((self.archive.path / "snapshots" / key).read_bytes())
        (self.archive.path / "objects" / m["normalized_sha256"]).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Archive changed"):
            self.screen()

    def test_discount_diagnostic_does_not_clear_receipt_or_restricted_instruments(self):
        key = self.archive.report["batches"]["newer"]["snapshots"][0]
        m = json.loads((self.archive.path / "snapshots" / key).read_bytes())
        item = archive_screen._assessment(m, "AAA", [], set())
        self.assertEqual(item["status"], "REFERENCE_CANDIDATE")
        self.assertFalse(item["research_authorized"])
        m["schema"] = 3
        fund = m["funds"]["AAA"]
        fund["validation"]["flags"] = [dict(reason="return_gap", date="2024-01-02")]
        fund["cash_diagnostics"]["2024-01-02"] = "consistent_with_backward_adjustment"
        fund["evidence"]["flagged_responses"] = ["AAA-eod.json"]
        fund["coverage"].update(status="REVIEW", unexpected_rows=0, duplicate_rows=0, missing_sessions=2,
              gaps=[dict(first="2024-01-05", last="2024-01-08", sessions=2)])
        f = archive_screen._assessment(m, "AAA", [], {"2024-01-05", "2024-01-08"})
        self.assertEqual(f["missing_dates"], ["2024-01-05", "2024-01-08"])
        self.assertEqual(f["discount_consistent_dates"], ["2024-01-02"])
        self.assertEqual(len(f["blockers"]), 3)
        self.assertEqual(f["status"], "BLOCKED")
