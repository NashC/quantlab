import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quantlab import historian, world_database, world_quality, world_venue_coverage


class WorldVenueCoverageTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = folder / "2026-01-01.sqlite"
        self.database = folder / "world.duckdb"
        self.archive = historian.connection(self.source, create=True)
        self.addCleanup(self.archive.close)
        self.enterContext(patch.object(world_database, "room"))
        self.enterContext(patch.object(historian, "capacity", return_value={"restore_bytes": 0}))
        self.save("exchanges", [dict(Code="US"), dict(Code="TO")])
        self.save("active US", [self.listing("HOME", "NYSE", "USD")])
        self.save("active TO", [self.listing(code, "TSX", "CAD")
                                for code in ("EMPTY", "NEXT", "OLD", "STEADY", "WAIT")])
        self.save("eod TO OLD", self.bars())
        self.save("div TO OLD", self.dividends("2025-12-19"))
        self.save("eod TO STEADY", self.bars())
        self.save("div TO STEADY", self.dividends("2025-12-19"))
        self.baseline = self.refresh()

    @staticmethod
    def listing(code, venue, currency):
        return dict(Code=code, Name=code, Exchange=venue, Currency=currency, Type="Common Stock")

    @staticmethod
    def bars():
        return [dict(date=day, open=10, high=10, low=10, close=10, adjusted_close=10, volume=100)
                for day in ("2025-12-19", "2025-12-23")]

    @staticmethod
    def dividends(*days):
        return [dict(date=day, currency="CAD", unadjustedValue="0.10") for day in days]

    def save(self, job, payload):
        content = json.dumps(payload).encode()
        seq, = self.archive.execute("SELECT count(*) FROM responses").fetchone()
        stamp = f"2026-01-01T00:00:{seq:02}+00:00"
        historian.save(self.archive, job, dict(status="ok", job=job, sha256=historian.digest(content),
                                               reserved=stamp, received=stamp), content)

    def refresh(self):
        world_database.refresh(self.source, self.database)
        proof = world_database.refresh(self.source, self.database, verify=True)
        report, _ = world_quality.build(self.database, self.source, proof=proof)
        return report

    def test_waiting_then_us_only_growth_and_reject_stale_projection(self):
        waiting = world_venue_coverage.build(self.database, previous=self.baseline, current=self.baseline)
        self.assertEqual(waiting["state"], "waiting_for_new_receipts")
        self.save("eod US HOME", self.bars())
        current = self.refresh()
        us_only = world_venue_coverage.build(self.database, previous=self.baseline, current=current)
        self.assertEqual((us_only["state"], us_only["new_receipts"], us_only["venues"]),
                         ("no_new_non_us_histories", 1, []))
        with self.assertRaisesRegex(ValueError, "does not match venue coverage projection"):
            world_venue_coverage.build(self.database, previous=self.baseline, current=self.baseline)
        fork = dict(self.baseline, checkpoint=dict(self.baseline["checkpoint"], receipt_lineage_sha256="0"*64))
        with self.assertRaisesRegex(ValueError, "different receipt history"):
            world_venue_coverage.build(self.database, previous=fork, current=current)

    def test_non_us_batch_keeps_calendar_unknown_and_rechecks_preceding_actions(self):
        self.save("splits TO OLD", [])
        self.save("eod TO NEXT", self.bars())
        self.save("div TO NEXT", self.dividends("2025-12-19", "2025-12-21", "2025-12-24"))
        self.save("splits TO NEXT", [])
        self.save("div TO WAIT", self.dividends("2025-12-19"))
        self.save("eod TO EMPTY", [])
        self.save("div TO EMPTY", self.dividends("2025-12-19"))
        current = self.refresh()
        report = world_venue_coverage.build(self.database, previous=self.baseline, current=current,
                                            recheck_tables=True)
        self.assertEqual((report["state"], report["new_non_us_history_receipts"]), ("reported", 7))
        venue, = report["venues"]
        self.assertEqual((venue["market"], venue["venue"], venue["addresses"], venue["newly_started"]),
                         ("TO", "TSX", 4, 3))
        self.assertEqual((venue["complete"], venue["partial"], venue["tested"], venue["unknown"]), (2, 2, 0, 4))
        self.assertIsNone(venue["missing_sessions"])
        self.assertIsNone(venue["off_calendar_bars"])
        self.assertEqual({row["reason"]: row["addresses"] for row in report["unknown_calendar_coverage"]},
                         {"no_normalized_prices": 1, "price_pending": 1, "unsupported_calendar": 2})
        actions, = report["action_coverage"]
        self.assertEqual(actions["normalized_events"], 6)
        self.assertEqual(actions["matched_price_date"], 2)
        self.assertEqual(actions["outside_price_span"], 1)
        self.assertEqual(actions["price_pending"], 1)
        self.assertEqual(actions["no_normalized_prices"], 1)
        self.assertEqual(actions["unmatched_price_date"], 1)
        self.assertEqual(actions["unmatched_calendar_unknown"], 1)
        self.assertEqual(actions["unmatched_outside_regular_session"], 0)

    def test_standalone_recheck_rejects_mismatched_current_receipt_history(self):
        self.save("eod TO NEXT", self.bars())
        current = self.refresh()
        fork = dict(current, checkpoint=dict(current["checkpoint"], receipt_lineage_sha256="0"*64))
        with self.assertRaisesRegex(ValueError, "Current quality report has different receipt history"):
            world_venue_coverage.build(self.database, previous=self.baseline, current=fork, recheck_tables=True)

    def test_ambiguous_listing_does_not_supply_a_venue(self):
        self.save("delisted TO", [self.listing("NEXT", "TSXV", "CAD")])
        self.save("eod TO NEXT", self.bars())
        report = world_venue_coverage.build(self.database, previous=self.baseline, current=self.refresh())
        venue, = report["venues"]
        unknown, = report["unknown_calendar_coverage"]
        self.assertIsNone(venue["venue"])
        self.assertEqual((unknown["reason"], unknown["addresses"]), ("ambiguous_listing", 1))
