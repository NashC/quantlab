import json
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from quantlab import historian, world_database, world_quality


class WorldQualityTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.folder / "2026-01-01.sqlite"
        self.database = self.folder / "quality.duckdb"
        self.source_db = historian.connection(self.source, create=True)
        self.addCleanup(self.source_db.close)
        self.enterContext(patch.object(world_database, "room"))
        self.enterContext(patch.object(historian, "capacity", return_value={"restore_bytes": 0}))
        self.save("exchanges", [dict(Code="US")])
        self.listing = dict(Code="ABC", Exchange="NYSE ARCA", Currency="USD", Name="A", Type="ETF")
        self.save("active US", [self.listing, dict(self.listing, Code="XYZ"), dict(Code="bad/name")])
        self.bar = dict(open=10, high=10, low=10, close=10, adjusted_close=10, volume=100)
        self.save("eod US ABC", [dict(self.bar, date=day) for day in ("2025-12-23", "2025-12-26")])
        self.save("div US ABC", [
            dict(date="2025-12-24", currency="USD", unadjustedValue="0.10"),
            dict(date="2025-12-25", currency="USD", unadjustedValue="0.20"),
        ])
        self.save("splits US ABC", [])
        self.save("delisted US", [])

    def save(self, job, payload):
        content = json.dumps(payload).encode()
        seq = self.source_db.execute("SELECT count(*) FROM responses").fetchone()[0]
        stamp = f"2026-01-01T00:00:{seq:02}+00:00"
        historian.save(self.source_db, job, dict(status="ok", job=job, sha256=historian.digest(content),
                                                reserved=stamp, received=stamp), content)

    def refresh(self):
        world_database.refresh(self.source, self.database)
        return world_database.refresh(self.source, self.database, verify=True)

    def test_pins_report_and_distinguishes_holiday_from_single_missing_session(self):
        proof = self.refresh()
        report, index = world_quality.build(self.database, self.source, proof=proof)
        self.assertEqual(report["database_state"], "caught_up")
        self.assertEqual(report["review_priorities"][0]["matching"], 1)
        self.assertEqual(report["directory"]["coverage"][0]["untouched"], 1)
        self.assertEqual(report["directory"]["unsupported_entries"][0]["entries"], 1)
        self.assertEqual(report["directory"]["pending_directory_jobs"], ["active INDX", "delisted INDX"])
        gaps, = report["diagnostics"]["gap_examples"]
        self.assertEqual(gaps["first_missing_session"].isoformat(), "2025-12-24")
        self.assertEqual(gaps["missing_sessions"], 1)
        self.assertEqual({x["timing"] for x in report["diagnostics"]["action_examples"]},
                         {"outside_regular_session", "regular_session_without_bar"})
        self.assertEqual(report["audit_sample"]["addresses"][0]["code"], "ABC")
        self.assertIn("Addresses With Off Calendar Bars | 0", world_quality.markdown(report))
        self.assertEqual((report, index), world_quality.build(self.database, self.source, proof=proof))

    def test_comparison_counts_new_prices_and_late_identity_changes(self):
        proof = self.refresh()
        report, index = world_quality.build(self.database, self.source, proof=proof)
        snapshot = self.folder / "previous.json.gz"
        world_quality.write_snapshot(snapshot, report, index)
        self.assertEqual(snapshot.stat().st_mode & 0o077, 0)
        previous = world_quality.read_snapshot(snapshot)
        self.save("active INDX", [dict(Code="IDX", Currency="USD")])
        self.save("eod US XYZ", [])
        old, _ = world_quality.build(self.database, self.source, proof=proof)
        self.assertEqual((old["database_state"], old["projection_lag_receipts"]), ("partial", 2))
        untouched, = [row for row in old["directory"]["endpoints"] if row["kind"] == "eod"]
        self.assertEqual((untouched["pending"], untouched["saved_empty"], untouched["saved_nonempty"]), (1, 0, 1))
        current = self.refresh()
        next_report, _ = world_quality.build(self.database, self.source, proof=current, previous=previous)
        self.assertEqual(next_report["changes"]["counts"], {"newly_started": 1})
        mismatched, _ = world_quality.build(self.database, self.source, proof=proof)
        self.assertEqual(mismatched["database_state"], "unverified")
        self.assertEqual(mismatched["proof_state"], "checkpoint_mismatch")

    def test_reports_zero_bars_and_counts_only_dates_with_no_other_bar_as_missing(self):
        proof = self.refresh()
        prior, prior_index = world_quality.build(self.database, self.source, proof=proof)
        legacy = {key: value for key, value in prior.items() if key != "all_zero_price_bars"}
        updated, _ = world_quality.build(self.database, self.source, proof=proof,
                                        previous=dict(report=legacy, index=prior_index), reuse=True)
        self.assertEqual(updated["all_zero_price_bars"]["price_rows"], 0)
        zero = dict.fromkeys(self.bar, 0)
        self.save("eod US XYZ", [dict(zero, date="2025-12-22"),
                                dict(zero, date="2025-12-23"),
                                dict(self.bar, date="2025-12-23", volume=0)])
        self.save("div US XYZ", [dict(date="2025-12-22", currency="USD", unadjustedValue="0.10"),
                                 dict(date="2025-12-22", currency="USD", unadjustedValue="0.20"),
                                 dict(date="2025-12-23", currency="USD", unadjustedValue="0.30")])
        self.save("splits US XYZ", [dict(date="2025-12-22", split="2/1")])
        report, _ = world_quality.build(self.database, self.source, proof=self.refresh(),
                                       previous=dict(report=prior, index=prior_index))
        flags = report["all_zero_price_bars"]
        self.assertEqual((flags["price_rows"], flags["addresses"], flags["dates_left_missing"], flags["new_price_rows"]),
                         (2, 1, 1, 2))
        self.assertEqual([item["ordinal"] for item in flags["examples"]], [0, 1])
        self.assertEqual(flags["actions_on_missing_dates"], {"dividends": 2, "splits": 1})
        self.assertIn("**1** price dates missing", world_quality.markdown(report))

    def test_late_delisted_directory_changes_existing_findings(self):
        # Rebuild a prefix without the final directory while preserving every response.
        world_database.refresh(self.source, self.database, limit=5)
        proof = world_database.refresh(self.source, self.database, verify=True)
        report, index = world_quality.build(self.database, self.source, proof=proof)
        next_report, _ = world_quality.build(self.database, self.source, proof=self.refresh(),
                                             previous=dict(report=report, index=index))
        self.assertEqual(next_report["changes"]["counts"], {"findings_changed": 1})

    def test_reports_coverage_for_partial_actions_and_off_calendar_bars(self):
        self.save("eod US XYZ", [dict(self.bar, date=day) for day in ("2025-12-27", "2025-12-28")])
        self.save("div US XYZ", [dict(date=day, currency="USD", unadjustedValue="0.10")
                                for day in ("2025-12-27", "2025-12-29")])
        self.save("active INDX", [dict(Code="IDX", Currency="USD")])
        self.save("div INDX IDX", [dict(date="2025-12-26", currency="USD", unadjustedValue="0.10")])
        report, _ = world_quality.build(self.database, self.source, proof=self.refresh())
        coverage = report["diagnostics"]["session_coverage"]
        self.assertEqual(sum(row["tested"] for row in coverage), 1)
        self.assertEqual(sum(row["unknown"] for row in coverage), 2)
        self.assertEqual(sum(row["off_calendar_bars"] for row in coverage), 2)
        self.assertEqual({row["reason"] for row in report["diagnostics"]["unknown_session_coverage"]},
                         {"fewer_than_two_regular_bars", "price_pending"})
        actions = report["diagnostics"]["action_coverage"]
        self.assertEqual(sum(row["normalized_events"] for row in actions), 5)
        self.assertEqual(sum(row["matched_price_date"] for row in actions), 1)
        self.assertEqual(sum(row["unmatched_price_date"] for row in actions), 2)
        self.assertEqual(sum(row["outside_price_span"] for row in actions), 1)
        self.assertEqual(sum(row["price_pending"] for row in actions), 1)

    def test_rejects_same_vintage_with_a_different_receipt_history(self):
        proof = self.refresh()
        report, index = world_quality.build(self.database, self.source, proof=proof)
        original = self.source_db.execute("SELECT original_zlib FROM responses WHERE job='eod US ABC'").fetchone()[0]
        # Whitespace changes the receipt hash without changing any normalized rows.
        changed = zlib.decompress(original) + b"\n"
        with self.source_db:
            self.source_db.execute("UPDATE responses SET sha256=?,original_zlib=? WHERE job='eod US ABC'",
                                   (historian.digest(changed), zlib.compress(changed)))
        self.save("active INDX", [dict(Code="IDX", Currency="USD")])
        fork = self.folder / "fork.duckdb"
        world_database.refresh(self.source, fork)
        fork_proof = world_database.refresh(self.source, fork, verify=True)
        with self.assertRaisesRegex(world_quality.IncompatibleSnapshot, "different receipt histories"):
            world_quality.build(fork, self.source, proof=fork_proof, previous=dict(report=report, index=index))
        with self.source_db:
            self.source_db.execute("UPDATE responses SET received=? WHERE rowid=6", ("2026-01-01T00:01:00+00:00",))
        with self.assertRaisesRegex(ValueError, "Source receipt does not match"):
            world_quality.build(self.database, self.source, proof=proof)

    def test_reuse_updates_catch_up_without_rescanning_diagnostics(self):
        proof = self.refresh()
        report, index = world_quality.build(self.database, self.source, proof=proof)
        self.save("active INDX", [dict(Code="IDX", Currency="USD")])
        with patch.object(world_quality, "session_diagnostics", side_effect=AssertionError("unexpected rescan")):
            reused, _ = world_quality.build(self.database, self.source, proof=proof, reuse=True,
                                            previous=dict(report=report, index=index))
        self.assertEqual(reused["database_state"], "partial")
        self.assertEqual(reused["projection_lag_receipts"], 1)
        self.assertEqual(reused["diagnostics"], report["diagnostics"])
