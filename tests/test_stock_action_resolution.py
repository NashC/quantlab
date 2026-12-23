from decimal import Decimal as D
from unittest import TestCase

import duckdb

from quantlab import stock_action_resolution as a


class ResolutionTests(TestCase):
    def test_issuer_basis_and_consolidation(self):
        def check(code,day,terms,cash):
            return a.diagnose(code,day,terms,D(cash),"USD",D(100),D(100))
        cb = check("CBSH","2025-12-02","105/100","0.28875")
        self.assertEqual(D(cb["literal_overstatement_bp"]),D("1.375"))
        self.assertFalse(cb["bookable"])
        fs = check("FSK","2020-06-16","1/4","0.15")
        self.assertEqual(fs["scope"],"warmup")
        self.assertEqual(D(fs["usd_per_old"])/D(fs["units"]),D("0.60"))
        self.assertEqual(D(fs["literal_overstatement_bp"]),0)
        tri = check("TRI","2023-06-23","963/1000","4.66574")
        # On 1m shares the literal treatment misses 957 shares and $4260.
        self.assertEqual(D(tri["literal_overstatement_bp"]),D("-9.996"))
        with self.assertRaises(ValueError):
            check("TRI","2023-06-24","963/1000","4.66574")

    def test_separate_securities_and_elections_are_not_cash(self):
        self.assertEqual(len(a.SPECIAL)+len(a.TERMS),16)
        for code,day in a.SPECIAL:
            r = a.diagnose(code,day,"11/10",D(1),"USD",D(10),D(11))
            self.assertNotIn("literal_overstatement_bp",r)
            self.assertFalse(r["bookable"])
            self.assertTrue(r["source"].startswith("https://"))
        with self.assertRaises(ValueError):
            a.diagnose("CNQ","2022-08-22","11/10",D(1),"CAD",D(10),D(11))

    def test_raw_join_duplicate_rejection_and_overlap(self):
        with duckdb.connect(":memory:") as db:
            db.execute("""
                CREATE TABLE receipts AS SELECT * FROM (VALUES (1,'FSK'),(2,'OTHER')) t(id,code);
                CREATE TABLE prices AS SELECT * FROM (VALUES
                  (1,date '2020-06-15',10,200),(1,date '2020-06-16',40,220),
                  (2,date '2020-06-16',40,210)) t(id,session,close_price,volume);
                CREATE TABLE distributions AS SELECT 1 id,date '2020-06-16' ex_date,
                  0.15 original_amount,'USD' currency;
                CREATE TABLE splits AS SELECT 1 id,date '2020-06-16' ex_date,'1/4' terms;
            """)
            dates = [("FSK","2020-06-16")]
            self.assertEqual(a.collisions(db,dates)[0]["kind"],"gross_terms")
            link = a.overlap(db,"FSK","OTHER","2020-06-15","2020-06-16")
            self.assertEqual(link["equal_closes"],1)
            self.assertEqual(link["equal_volumes"],0)
            db.execute("UPDATE prices SET session='2020-06-12' WHERE session='2020-06-15'")
            with self.assertRaisesRegex(ValueError,"prior session"):
                a.collisions(db,dates)
            db.execute("INSERT INTO prices SELECT * FROM prices WHERE id=2")
            with self.assertRaisesRegex(ValueError,"duplicated overlap"):
                a.overlap(db,"FSK","OTHER","2020-06-15","2020-06-16")
            db.execute("INSERT INTO splits SELECT * FROM splits")
            with self.assertRaisesRegex(ValueError,"Collision dates"):
                a.collisions(db,dates)
