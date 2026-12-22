from unittest import TestCase

import duckdb

from quantlab import venue_readiness as venue, world_database


class VenueTests(TestCase):
    def setUp(self):
        self.db = duckdb.connect()
        self.addCleanup(self.db.close)
        self.db.execute(world_database.DDL)
        self.days = ["2025-01-02","2025-01-03"]
        self.db.execute("""
            INSERT INTO listings (market,asset_class,population,venue,code,addressable,isin,currency)
            VALUES ('US','Common Stock','delisted','NYSE','ABC',true,'ID','USD'),
                   ('US','ETF','active','NASDAQ','XYZ',true,'T','USD'),
                   ('LSE','ETF','active','LSE','ABC',true,'ID','GBP');
            INSERT INTO receipts (id,market,code,kind,intake_state)
            SELECT i,'US','ABC',k,'STORED' FROM (VALUES (1,'eod'),(2,'div'),(3,'splits')) t(i,k);
            INSERT INTO receipts (id,market,code,kind,intake_state)
            SELECT id+3,'LSE',code,kind,intake_state FROM receipts;
            INSERT INTO prices (id,session,open_price,low,high,close_price,adjusted_close,volume)
            VALUES (1,'2025-01-02',4,3,5,4,4,2),(1,'2025-01-03',4,3,5,4,4,2)
        """)

    def run_screen(self):
        result = venue.screen(self.db,{"XNYS":self.days})
        self.assertFalse(result["eligible_for_backtest"])
        self.assertFalse(result["research_authorized"])
        self.assertEqual(sum(x.total() for x in result["totals"].values()),result["listings"])
        return result["totals"]

    def test_calendar_not_inherited_and_delisted_kept(self):
        r = self.run_screen()
        self.assertEqual(r["US/Common Stock"]["needs_action_and_lifecycle_review"],1)
        self.assertEqual(r["LSE/ETF"]["venue_or_units_unverified"],1)
        self.assertEqual(r["US/ETF"]["not_collected"],1)
        self.db.execute("UPDATE prices SET session='2025-01-02'")
        self.assertEqual(self.run_screen()["US/Common Stock"]["calendar_gap"],1)
        row = next(x for x in venue.screen(self.db,{"XNYS":self.days})["rows"]
                   if x["asset_class"]=="Common Stock")
        self.assertEqual((row["missing"],row["duplicate_or_extra"],row["isin"]), (1,1,"ID"))

    def test_flags_and_duplicate_identity(self):
        self.db.execute("UPDATE receipts SET intake_state=NULL WHERE id=2")
        self.assertEqual(self.run_screen()["US/Common Stock"]["intake_review"],1)
        self.db.execute("UPDATE prices SET high=3")
        self.assertEqual(self.run_screen()["US/Common Stock"]["invalid_or_duplicate"],1)
        self.db.execute("INSERT INTO listings SELECT * FROM listings WHERE market='US' AND code='ABC'")
        self.assertEqual(self.run_screen()["US/Common Stock"]["unresolved_address"],2)

    def test_partial_duplicate_and_blocked(self):
        self.db.execute("INSERT INTO findings (market,code,severity) VALUES ('US','ABC','BLOCK')")
        self.assertEqual(self.run_screen()["US/Common Stock"]["source_block"],1)
        self.db.execute("DELETE FROM receipts WHERE id=2")
        self.assertEqual(self.run_screen()["US/Common Stock"]["partial_capture"],1)
        self.db.execute("INSERT INTO receipts (id,market,code,kind) VALUES (10,'US','ABC','eod')")
        self.assertEqual(self.run_screen()["US/Common Stock"]["duplicate_receipt"],1)

    def test_mapped_venue_requires_exact_evidence(self):
        pair = ("TO","RY")
        row = (*pair, "Common Stock","active","TO","CAD",venue.pilot.IDENTITIES[pair])
        self.assertEqual(venue._calendar(row),"XTSE")
        self.assertIsNone(venue._calendar((*row[:-1],"OTHER")))
        self.assertIsNone(venue._calendar((*row[:-2],"USD",row[-1])))
