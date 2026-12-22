from unittest import TestCase

import duckdb

from quantlab import stock_coverage as coverage, world_database


class CoverageTests(TestCase):
    def setUp(self):
        db = self.db = duckdb.connect()
        self.addCleanup(db.close)
        db.execute(world_database.DDL)
        db.execute("""
            INSERT INTO listings (market, asset_class, population, code, addressable, isin, currency, venue)
            VALUES ('US','Common Stock','active','AAA',true,'A','USD','NASDAQ'),
                   ('US','Common Stock','delisted','BBB',true,'B','USD','NASDAQ'),
                   ('US','Common Stock','active','CC',true,'C','USD','NASDAQ'),
                   ('US','Common Stock','delisted','CC',true,'D','USD','NASDAQ'),
                   ('US','ETF','active','DDD',true,'D','USD','NASDAQ');
            INSERT INTO receipts (id,market,code,kind)
            VALUES (1,'US','AAA','eod'),(2,'US','AAA','div'),(3,'US','AAA','splits'),
                   (4,'US','BBB','eod');
            INSERT INTO prices (id,session,close_price,adjusted_close,volume)
            VALUES (1,'2025-01-02',10,10,1),(1,'2025-01-03',11,11,1),
                   (4,'2025-01-02',4,4,1),(4,'2025-01-02',4,4,1)
        """)
        self.days=["2025-01-02","2025-01-03"]

    def window(self):
        _,codes=coverage._inventory(self.db)
        return coverage._window(self.db,self.days,codes,self.days[1])["populations"]

    def test_directory_and_cash_evidence_stay_distinct(self):
        self.db.execute("""
            INSERT INTO distributions (id,ex_date,payable) VALUES
              (2,'2025-01-02','2025-01-10'),(2,'2025-01-02','missing'),
              (2,'2025-01-02','2025-01-01'),(2,'2025-01-02','2025-01-02')
        """)
        result = coverage._evidence(self.db)
        self.assertEqual(result["distributions"]["active"],
                         dict(total=4,deferred=1,before_ex_date=1,missing_or_invalid=1))
        self.assertIn("historical_membership",result["unverified"])
        self.assertIn("terminal_proceeds",result["unverified"])

    def test_deduplication_and_missing_response(self):
        populations,codes=coverage._inventory(self.db)
        self.assertEqual(set(codes),{"AAA","BBB"})
        for bucket in populations.values():
            self.assertEqual(bucket["listings"],2)
            self.assertEqual(bucket["ambiguous_code"],1)
        self.assertEqual(populations["delisted"]["missing_div"],1)
        result=self.window()
        self.assertEqual(result["active"]["basic_candidates"],1)
        self.assertEqual(result["delisted"]["incomplete_calendar"],1)
        self.assertEqual(result["delisted"]["observed_in_period"],0)

    def test_in_period_entry_and_bad_volume(self):
        self.db.execute("UPDATE prices SET session='2025-01-03' WHERE id=4")
        self.db.execute("UPDATE prices SET volume=0 WHERE id=1 AND session='2025-01-03'")
        result=self.window()
        self.assertEqual(result["delisted"]["observed_in_period"],1)
        self.assertEqual(result["delisted"]["complete_bars"],0)
        self.assertEqual(result["active"]["extra_or_invalid"],1)
        self.assertEqual(result["active"]["observed_in_period"],0)
