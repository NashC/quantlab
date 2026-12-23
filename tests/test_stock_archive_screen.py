from unittest import TestCase
from unittest.mock import patch

import duckdb

from quantlab import stock_archive_screen as screen, stock_archive_actions, world_database, world_quality


class ScreenTests(TestCase):
    def setUp(self):
        db = self.db = duckdb.connect()
        self.addCleanup(db.close)
        db.execute(world_database.DDL)
        db.execute("""
            INSERT INTO listings (id,market, asset_class, population, code, addressable, isin, currency, venue)
            VALUES (1,'US','Common Stock','active','A',true,'X','USD','NASDAQ'),
                   (2,'US','Common Stock','delisted','B',true,'Y','USD','NYSE'),
                   (1,'US','Common Stock','active','C',true,'Z','USD','NYSE'),
                   (1,'US','ETF','active','Q',true,'z','USD','NASDAQ'),
                   (2,'US','Common Stock','delisted','D',true,NULL,'USD','PINK');
            INSERT INTO receipts (id,market,code,kind)
                VALUES (1,'US',NULL,'active'),(2,'US',NULL,'delisted');
            INSERT INTO receipts(id,market,code,kind,source_rows,intake_state,issues,job,sha256)
                SELECT row_number() OVER (ORDER BY code,kind)+2,'US',code,kind,0,'REVIEW','{"empty":1}',
                       kind||' US '||code,repeat('a',64)
                FROM (VALUES ('A'),('B'),('C')) t(code)
                CROSS JOIN (VALUES ('eod'),('div'),('splits')) k(kind);
        """)
        self.days = screen.sessions()
        db.execute("""INSERT INTO prices(id,session,open_price,high,low,close_price,adjusted_close,volume)
            SELECT id,unnest(?::DATE[]),10,11,9,10,10,100 FROM receipts WHERE kind='eod'""",[self.days])
        db.execute("UPDATE receipts SET source_rows=503,intake_state='STORED',issues='{}' WHERE kind='eod'")

    def test_unreviewed_prices_do_not_reach_action_stage(self):
        self.db.execute("UPDATE receipts SET issues='broken' WHERE kind='eod' AND code='A'")
        result=screen._prepare(self.db,self.days)
        self.assertEqual(result["active"]["first_exclusion"]["unreviewed_price_receipt"],1)
        self.assertEqual(self.db.execute("SELECT * FROM stock_scope").fetchall(),[("B",)])

    def test_integrated_actions_and_populations(self):
        populations = screen._prepare(self.db, self.days)
        self.assertEqual(populations["active"]["first_exclusion"], {"shared_isin":1})
        self.assertEqual(populations["delisted"]["first_exclusion"], {"missing_eod":1})
        self.assertEqual(populations["delisted"]["all_exclusions"]["missing_isin"], 1)
        stock_archive_actions.classify(self.db)
        result = screen._summary(self.db, {}, self.days, populations)
        self.assertEqual(result["actions"]["states"], {"NO_ACTIONS":2})
        self.assertEqual((result["evaluated"], result["complete_prices"], result["preliminary"]), (4,3,2))
        self.assertEqual((result["blocked"], result["runnable"]), (4,0))
        self.db.execute("DELETE FROM stock_action_review WHERE code='B'")
        with self.assertRaisesRegex(ValueError, "Mismatched"):
            screen._summary(self.db, {}, self.days, populations)

    def test_duplicate_does_not_fill_gap_and_null_bars_are_invalid(self):
        self.db.execute("""UPDATE prices SET session='2024-01-02' WHERE session='2024-01-03' AND
            id IN (SELECT id FROM receipts WHERE code='A');
            UPDATE prices SET high=NULL WHERE session='2024-01-02' AND
            id IN (SELECT id FROM receipts WHERE code='B')""")
        populations = screen._prepare(self.db, self.days)
        reasons = populations["active"]["all_exclusions"]
        self.assertEqual((reasons["missing_sessions"], reasons["duplicate_sessions"]), (1,1))
        self.assertEqual(populations["delisted"]["all_exclusions"]["invalid_bar"], 1)
        self.assertFalse(self.db.execute("SELECT * FROM stock_scope").fetchall())

    def test_prefix_hides_new_capture_without_backdating_coverage(self):
        db = self.db
        db.execute("INSERT INTO receipts(id,market,code,kind) VALUES (12,'US','D','eod')")
        db.execute("INSERT INTO prices(id,session) VALUES (12,'2024-02-01')")
        full, prefix = world_quality.receipt_lineage(db, prior_count=11)
        report = dict(report_version=world_quality.VERSION,research_authorized=False,
                      checkpoint=dict(receipt_lineage_sha256=full))
        with patch.object(screen.pilot_projection, "COUNT", 11), patch.object(
                screen.dates, "verified_checkpoint", return_value=dict(vintage="test",responses=12)):
            with self.assertRaisesRegex(ValueError, "lineage"):
                screen._pin(db, report)
            with patch.object(screen.pilot_projection, "LINEAGE", prefix):
                self.assertEqual(screen._pin(db, report)["responses"], 11)
        self.assertFalse(db.execute("SELECT * FROM prices WHERE id=12").fetchall())
        self.assertFalse(db.execute("SELECT * FROM receipts WHERE id=12").fetchall())

    def test_unaddressable_reused_and_late_listing_rows_stay_in_denominator(self):
        self.db.execute("""
            INSERT INTO listings(market,asset_class,population,code,addressable) VALUES
                ('US','Common Stock','delisted','A',TRUE),
                ('US','Common Stock','delisted',NULL,FALSE);
            INSERT INTO prices(id,session,open_price,high,low,close_price,adjusted_close,volume)
                SELECT id,'2024-01-01',10,10,10,10,10,10 FROM receipts WHERE code='B' AND kind='eod';
            INSERT INTO receipts(id,market,kind,code) VALUES(99,'US','div','C');
        """)
        populations = screen._prepare(self.db, self.days)
        self.assertEqual(populations["delisted"]["first_exclusion"],
                         dict(unaddressable=1, ambiguous_code=1, missing_eod=1, off_calendar=1))
        self.assertEqual(populations["active"]["first_exclusion"],
                         dict(ambiguous_code=1, duplicate_div=1))
        stock_archive_actions.classify(self.db)
        result = screen._summary(self.db, {}, self.days, populations)
        self.assertEqual(result["excluded_before_actions"], 6)
        self.assertEqual(result["actions"]["totals"]["dividends"], 0)
