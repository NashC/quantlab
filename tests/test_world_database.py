import io
import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import duckdb

from quantlab import historian as h, world_database as w


class WorldDatabaseTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source, self.output = root/"2026-01-01.sqlite", root/"test.duckdb"
        self.writer = h.connection(self.source, create=True)
        self.addCleanup(self.writer.close)
        self.enterContext(patch.object(w, "room"))
        self.enterContext(patch.object(h, "capacity", return_value={"restore_bytes": 0}))
        self.index = 0
        self.save("exchanges", [dict(Code="US"), dict(Code="TO")])
        self.listing = dict(Code="ABC", Currency="USD", Name="A", Type="ETF")
        self.save("active US", [self.listing, dict(Code="A&B"), dict(Code="bad/name")])
        self.bar = dict(date="2025-12-31", open=1, high=2, low=1, close="1.1234567890123456",
                        adjusted_close=1, volume=500)

    def save(self, job, rows):
        raw = json.dumps(rows).encode()
        self.index += 1
        stamp = f"2026-01-01T00:00:{self.index:02}+00:00"
        h.save(self.writer, job, dict(status="ok", job=job, sha256=h.digest(raw),
                                    reserved=stamp, received=stamp), raw)

    def refresh(self, **kwargs):
        return w.refresh(self.source, self.output, **kwargs)

    def query(self, sql):
        with duckdb.connect(str(self.output), read_only=True) as db:
            return db.execute(sql).fetchall()

    def test_resumable_partial_to_complete_and_late_directory(self):
        self.save("eod US ABC", [self.bar, dict(self.bar, date="2026-01-01")])
        self.save("div US ABC", [])
        self.save("splits US ABC", [])
        self.assertEqual(self.refresh(limit=3)["addresses"], {"PARTIAL": 1})
        self.assertEqual(self.query("SELECT dividend_rows,split_rows FROM coverage"), [(None, None)])
        self.assertEqual(self.refresh()["addresses"], {"REVIEW": 1})
        self.assertEqual(self.query("SELECT dividend_rows,split_rows FROM coverage"), [(0, 0)])
        self.save("delisted US", [])
        report = self.refresh()
        self.assertEqual(report["addresses"], {"SCREENED": 1})
        self.assertEqual(report["prefix_sha256"], h.verify(self.writer)["sha256"])
        self.assertEqual(self.refresh()["added"], 0)
        self.assertEqual(self.query("SELECT code,addressable FROM listings ORDER BY ordinal"),
                         [("ABC", True), ("A&B", True), ("bad/name", False)])
        self.assertEqual(self.query("SELECT session,close_price,ordinal,research_authorized FROM world_prices WHERE ordinal=0"),
                         [(date(2025,12,31), Decimal("1.1234567890123456"), 0, False)])
        self.assertEqual(self.output.stat().st_mode & 0o077, 0)

    def test_incremental_replay_matches_full_with_partial_history_and_late_directory(self):
        self.save("eod US ABC", [self.bar])
        self.save("eod US A&B", [dict(self.bar, close="2")])
        self.refresh()
        baseline = self.refresh(verify=True)
        self.assertTrue(baseline["verified"])
        self.save("div US ABC", [])
        self.save("splits US ABC", [])
        appended = self.refresh(replay_base=baseline["projection_key"])
        self.assertEqual(appended["replayed_responses"], 2)
        self.assertEqual(appended["projection_key"], self.refresh(verify=True)["projection_key"])
        self.save("delisted US", [self.listing])
        late = self.refresh(replay_base=appended["projection_key"])
        self.assertEqual(late["replayed_responses"], 1)
        self.assertEqual(late["addresses"], dict(BLOCK=1, PARTIAL=1))
        self.assertEqual(late["projection_key"], self.refresh(verify=True)["projection_key"])
        self.assertFalse(self.refresh(replay_base=baseline["projection_key"])["verified"])

    def test_replay_rejects_changed_tail_even_if_row_counts_match(self):
        self.refresh()
        baseline = self.refresh(verify=True)
        self.save("eod US ABC", [self.bar])
        publish = w.publish

        def faulty(db, source, batch, *args):
            row, = batch["prices"]
            batch["prices"] = [(*row[:-1], "0")]
            publish(db, source, batch, *args)

        with patch.object(w, "publish", side_effect=faulty):
            with self.assertRaisesRegex(ValueError, "mismatch in prices"):
                self.refresh(replay_base=baseline["projection_key"])
        self.assertFalse(self.refresh(replay_base=baseline["projection_key"])["verified"])
        with self.assertRaisesRegex(ValueError, "mismatch in prices"):
            self.refresh(verify=True)

    def test_identity_collision_and_other_market(self):
        self.save("eod US ABC", [self.bar])
        self.save("div US ABC", [dict(date="2025-12-31", currency="USD", unadjustedValue="0.10", value="0.05")])
        self.save("splits US ABC", [dict(date="2024-12-31", split="2/1")])
        self.refresh()
        self.save("delisted US", [self.listing])
        self.save("active TO", [self.listing])
        self.save("eod TO ABC", [])
        self.assertEqual(self.refresh()["addresses"], {"BLOCK": 1, "PARTIAL": 1})
        self.assertEqual(self.query("SELECT market FROM quality_queue WHERE reason='ambiguous_identity'"), [("US",)])
        self.assertEqual(self.query("SELECT market, terms FROM world_splits"), [("US", "2/1")])
        self.assertEqual(self.query("SELECT original_amount,adjusted_amount FROM world_distributions"),
                         [(Decimal("0.1"), Decimal("0.05"))])
        self.assertEqual(self.query("SELECT count(*) FROM world_prices"), [(1,)])

    def test_rejected_rows_preserve_ordinal_and_block(self):
        self.save("eod US ABC", [None, dict(self.bar, close="0.12345678901234567"), self.bar, self.bar])
        self.save("div US ABC", [])
        self.save("splits US ABC", [])
        report = self.refresh()
        self.assertEqual(report["addresses"], {"BLOCK": 1})
        self.assertEqual(self.query("SELECT ordinal FROM rejects ORDER BY ordinal"), [(0,), (1,)])
        self.assertEqual(self.query("SELECT ordinal FROM world_prices ORDER BY ordinal"), [(2,), (3,)])
        self.assertEqual(self.query("SELECT occurrences FROM findings WHERE reason='rejected_rows'"), [(2,)])

    def test_no_partial_commit_if_screen_fails_or_intake_changed(self):
        self.refresh()
        self.save("eod US ABC", [self.bar])
        with patch.object(w, "screen", side_effect=ValueError("bad screen")):
            with self.assertRaisesRegex(ValueError, "bad screen"):
                self.refresh()
        self.assertEqual(self.query("SELECT responses FROM checkpoint"), [(2,)])
        self.assertEqual(self.query("SELECT count(*) FROM prices"), [(0,)])
        with self.writer:
            self.writer.execute("UPDATE responses SET rows=9 WHERE rowid=3")
        with self.assertRaisesRegex(ValueError, "Intake"):
            self.refresh()

    def test_new_receipt_during_screen_waits_for_the_next_refresh(self):
        self.save("eod US ABC", [self.bar])
        original = w.screen

        def receive(*args):
            self.save("div US ABC", [])
            return original(*args)

        with patch.object(w, "screen", side_effect=receive):
            report = self.refresh()
        self.assertEqual(report["responses"], 3)
        self.assertFalse(report["caught_up"])
        self.assertEqual((report["pending_at_start"], report["pending_at_finish"]), (0, 1))
        self.assertEqual(self.query("SELECT dividend_rows FROM coverage"), [(None,)])
        self.assertEqual(self.refresh(verify=True)["pending_at_start"], 1)
        caught_up = self.refresh()
        self.assertEqual(caught_up["added"], 1)
        self.assertTrue(caught_up["caught_up"])
        self.assertEqual(self.query("SELECT dividend_rows FROM coverage"), [(0,)])

    def test_refuse_changed_source_and_mixed_vintage(self):
        self.refresh()
        with self.writer:
            self.writer.execute("UPDATE responses SET original_zlib=x'00' WHERE rowid=1")
        with self.assertRaisesRegex(ValueError, "archive changed"):
            self.refresh()
        with self.writer:
            self.writer.execute("DELETE FROM responses WHERE rowid=2")
        with self.assertRaisesRegex(ValueError, "truncated"):
            self.refresh()
        with duckdb.connect(str(self.output)) as db:
            db.execute("UPDATE checkpoint SET screen_version=0")
        with self.assertRaisesRegex(ValueError, "version changed"):
            self.refresh()

    def test_replay_checks_values_and_findings_without_importing_newer_data(self):
        self.save("eod US ABC", [self.bar])
        self.refresh()
        self.save("div US ABC", [])
        report = self.refresh(verify=True)
        self.assertTrue(report["verified"])
        self.assertEqual(report["pending_at_start"], 1)
        self.assertEqual(self.query("SELECT count(*) FROM receipts"), [(3,)])
        with duckdb.connect(str(self.output)) as db:
            db.execute("UPDATE prices SET close_price=100")
        with self.assertRaisesRegex(ValueError, "changed since checkpoint"):
            self.refresh()
        self.assertEqual(self.query("SELECT responses FROM checkpoint"), [(3,)])
        with self.assertRaisesRegex(ValueError, "mismatch in prices"):
            self.refresh(verify=True)
        with duckdb.connect(str(self.output)) as db:
            db.execute("UPDATE prices SET close_price=1.1234567890123456")
            db.execute("DELETE FROM findings")
        with self.assertRaisesRegex(ValueError, "findings differ"):
            self.refresh(verify=True)
        with self.assertRaisesRegex(ValueError, "changed since checkpoint"):
            self.refresh()

    def test_row_accounting_failure_rolls_back_before_checkpoint_advance(self):
        self.refresh()
        self.save("eod US ABC", [self.bar])
        original = w.append

        def lose_price(db, table, rows):
            if table != "prices":
                original(db, table, rows)

        with patch.object(w, "append", side_effect=lose_price):
            with self.assertRaisesRegex(ValueError, "Row count mismatch for prices"):
                self.refresh()
        self.assertEqual(self.query("SELECT responses FROM checkpoint"), [(2,)])
        self.assertEqual(self.query("SELECT count(*) FROM findings"), [(0,)])
        self.assertEqual(self.refresh()["added"], 1)
        self.assertTrue(self.refresh(verify=True)["verified"])

    def test_changed_authorization_view_stops_both_verification_and_refresh(self):
        self.refresh()
        with duckdb.connect(str(self.output)) as db:
            db.execute("CREATE OR REPLACE VIEW world_prices AS SELECT true AS research_authorized")
        for verify in (False, True):
            with self.assertRaisesRegex(ValueError, "tables or views"):
                self.refresh(verify=verify)

    def test_clean_price_view_explicitly_upgrades_legacy_v2_without_changing_raw_rows(self):
        self.save("eod US ABC", [dict(self.bar, volume=0),
                                dict(self.bar, date="2026-01-01", open=0, high=0, low=0,
                                     close=0, adjusted_close=0, volume=0),
                                dict(self.bar, date="2026-01-02")])
        self.refresh()
        before = self.refresh(verify=True)["projection_key"]
        with duckdb.connect(str(self.output)) as db:
            db.execute("DROP VIEW world_clean_prices")
        self.assertEqual(self.refresh(verify=True)["projection_key"], before)
        self.assertEqual(self.refresh()["added"], 0)
        self.assertEqual(self.query("SELECT count(*) FROM duckdb_views() WHERE view_name='world_clean_prices'"), [(0,)])
        with self.assertRaisesRegex(ValueError, "Read-only replay cannot install"):
            self.refresh(verify=True, install_clean_view=True)
        self.assertEqual(self.refresh(install_clean_view=True)["added"], 0)
        self.assertEqual(self.query("SELECT ordinal, volume FROM world_clean_prices ORDER BY ordinal"),
                         [(0, Decimal(0)), (2, Decimal(500))])
        self.assertEqual(self.query("SELECT ordinal FROM world_prices ORDER BY ordinal"), [(0,), (1,), (2,)])
        self.assertEqual(self.refresh(verify=True)["projection_key"], before)
        with duckdb.connect(str(self.output)) as db:
            db.execute("CREATE OR REPLACE VIEW world_clean_prices AS SELECT * FROM world_prices")
        with self.assertRaisesRegex(ValueError, "tables or views"):
            self.refresh(verify=True)

    def test_unbound_history_cannot_enter_cache(self):
        self.save("eod US UNKNOWN", [])
        with self.assertRaisesRegex(ValueError, "directory entry"):
            self.refresh()
        self.assertEqual(self.query("SELECT count(*) FROM receipts"), [(0,)])

    def test_follow_waits_without_holding_database_and_screens_new_receipts(self):
        polls = []

        def tick(interval):
            self.assertEqual(interval, 300)
            polls.append(self.query("SELECT responses FROM checkpoint")[0][0])
            if len(polls) == 2:
                self.save("eod US ABC", [])
            if len(polls) == 3:
                raise KeyboardInterrupt

        with patch.object(h, "ROOT", self.source.parent), patch.object(w.time, "sleep", side_effect=tick), \
                patch("sys.argv", ["world_database", self.source.stem, "--out", str(self.output), "--follow"]), \
                patch("sys.stdout", new=io.StringIO()) as stdout, patch.object(w.os, "umask"), \
                self.assertRaises(KeyboardInterrupt):
            w.main()
        self.assertEqual(polls, [2, 2, 3])
        self.assertEqual(stdout.getvalue().count('"prefix_sha256"'), 2)
        self.assertEqual(self.query("SELECT code FROM findings WHERE reason='empty'"), [("ABC",)])


class CapacityTests(unittest.TestCase):
    def test_floor_includes_restore_and_growth(self):
        with patch.object(w.shutil, "disk_usage") as usage:
            usage.return_value.free = h.FLOOR + (3 << 30)
            with self.assertRaisesRegex(ValueError, "50 GiB"):
                w.room(Path.cwd(), 100)
