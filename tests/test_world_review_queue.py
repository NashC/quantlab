import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from quantlab import world_database, world_quality, world_review_queue
from quantlab.calendar import xnys


class WorldReviewQueueTests(unittest.TestCase):
    def setUp(self):
        self.database = Path(self.enterContext(TemporaryDirectory())) / "world.duckdb"
        with duckdb.connect(str(self.database)) as db:
            world_database.initialize(db, "fixture")
            self.receipt(db, 1, "active", "US", None)
            self.receipt(db, 2, "active", "TO", None)
            db.executemany("INSERT INTO listings VALUES (?,?, 'active', ?,?,?,?,?,'ETF',NULL,true)", [
                (1, "US", 0, "FIRST", "First", "NYSE ARCA", "USD"),
                (1, "US", 1, "REPEAT", "Repeat", "NYSE ARCA", "USD"),
                (1, "US", 2, "GAP", "Gap", "NYSE ARCA", "USD"),
                (2, "TO", 0, "FOREIGN", "Foreign", "TO", "CAD"),
            ])
            start, end = date(2025, 1, 2), date(2025, 3, 12)
            same_span = [session.date() for session in xnys(start, end).sessions_in_range(start, end)]
            self.receipt(db, 3, "eod", "US", "FIRST")
            self.prices(db, 3, same_span)
            self.receipt(db, 4, "eod", "US", "GAP")
            self.prices(db, 4, [date(2025, 1, day) for day in (2, 4, 6)])
            self.baseline = self.quality(db, 4)
            self.receipt(db, 5, "eod", "US", "REPEAT")
            self.prices(db, 5, same_span)
            self.receipt(db, 6, "div", "US", "GAP")
            self.receipt(db, 7, "eod", "TO", "FOREIGN")
            self.prices(db, 7, [date(2025, 1, day) for day in (2, 6)])
            self.receipt(db, 8, "div", "TO", "FOREIGN")
            db.executemany("INSERT INTO distributions VALUES (?,0,'2025-01-03',?,1,1,NULL,NULL,NULL,NULL)",
                           [(6, "USD"), (8, "CAD")])
            self.current = self.quality(db, 8)

    @staticmethod
    def receipt(db, receipt, kind, market, code):
        job = f"{kind} {market}" + (f" {code}" if code is not None else "")
        db.execute("INSERT INTO receipts(id,job,kind,market,code,sha256) VALUES (?,?,?,?,?,?)",
                   [receipt, job, kind, market, code, f"{receipt:064x}"])

    @staticmethod
    def prices(db, receipt, sessions):
        rows = [(receipt, i, session, 10+i, 10+i, 10+i, 10+i, 10+i, 10)
                for i, session in enumerate(sessions)]
        db.executemany("INSERT INTO prices VALUES (?,?,?,?,?,?,?,?,?)", rows)

    @staticmethod
    def quality(db, responses):
        db.execute("UPDATE checkpoint SET responses=?, table_checks=?", [responses, world_database.table_checks(db)])
        saved = db.execute("SELECT * FROM checkpoint").fetchone()
        lineage, _ = world_quality.receipt_lineage(db)
        return dict(projection_verified=True, report_version=world_quality.VERSION, projection_lag_receipts=0,
                    checkpoint=dict(vintage=saved[0], schema=saved[1], screen_version=saved[2], responses=saved[3],
                                    source_sha256=saved[4], projection_key=world_database._projection_key(saved),
                                    receipt_lineage_sha256=lineage))

    def build(self, *, baseline=None, market=None):
        with duckdb.connect(str(self.database), read_only=True) as db:
            db.begin()
            return world_review_queue.build(db, self.current, 2025, 2025,
                                            baseline=baseline or self.baseline, market=market)

    def test_grouped_evidence_distinguishes_touched_history_from_new_observation(self):
        report = self.build()
        self.assertFalse(report["research_authorized"])
        self.assertEqual(report["summary"]["histories_with_new_receipts"], 3)
        self.assertEqual(report, self.build())
        groups = {(group["market"], group["reason"]): group for group in report["groups"]}
        gap = groups["US", "missing_expected_session"]
        self.assertEqual((gap["affected_histories"], gap["occurrences"],
                          gap["histories_touched_since_baseline"], gap["occurrences_on_new_receipts"]),
                         (1, 1, 1, 0))
        self.assertEqual(gap["histories_with_new_evidence"], 0)
        self.assertEqual(gap["examples"][0]["session"], date(2025, 1, 3))
        off_calendar = groups["US", "outside_mapped_calendar"]
        self.assertEqual(off_calendar["examples"][0]["session"], date(2025, 1, 4))
        action_gap = groups["US", "regular_session_without_bar"]
        self.assertEqual(action_gap["occurrences_on_new_receipts"], 1)
        self.assertEqual(action_gap["histories_with_new_evidence"], 1)
        self.assertIn(("TO", "calendar_unknown"), groups)
        self.assertIn("unsupported_calendar", {entry["reason"] for entry in report["unknown_calendar_coverage"]})
        duplicates = report["repeated_price_histories"]
        self.assertEqual((duplicates["groups"], duplicates["groups_with_new_receipts"]), (1, 1))
        _, prior = duplicates["examples"][0]["examples"]
        self.assertEqual(prior["code"], "FIRST")

    def test_market_scope_and_forked_snapshot(self):
        report = self.build(market="TO")
        self.assertEqual({group["market"] for group in report["groups"]}, {"TO"})
        self.assertEqual(report["summary"]["repeated_price_groups"], 0)
        with self.assertRaisesRegex(ValueError, "Market has no addressable listings"):
            self.build(market="T0")
        fork = dict(self.baseline, checkpoint=dict(self.baseline["checkpoint"], receipt_lineage_sha256="0" * 64))
        with self.assertRaisesRegex(ValueError, "baseline has different receipt history"):
            self.build(baseline=fork)

    def test_duplicate_cohorts_join_exact_members_across_quarters(self):
        first = dict(market="US", code="FIRST", receipt=3)
        repeat = dict(market="US", code="REPEAT", receipt=5)
        other = dict(market="US", code="OTHER", receipt=6)

        def block(month, members):
            return dict(quarter=date(2025, month, 1), signature=f"q{month}", first_session=date(2025, month, 2),
                        last_session=date(2025, month + 1, 28), observations=43, members=members)

        groups = [block(1, [first, repeat]), block(4, [repeat, first]), block(7, [first, other])]
        cohorts = world_review_queue.repeated_cohorts(groups, 4)
        self.assertEqual((cohorts["count"], cohorts["with_new_receipts"]), (2, 2))
        repeated, distinct = cohorts["examples"]
        self.assertEqual((repeated["matching_blocks"], repeated["matched_observations"]), (2, 172))
        self.assertEqual(repeated["examples"], [repeat, first])
        self.assertEqual([entry["signature"] for entry in repeated["block_examples"]], ["q1", "q4"])
        self.assertEqual(distinct["matching_blocks"], 1)
