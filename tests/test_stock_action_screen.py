from unittest import TestCase

import duckdb

from quantlab import stock_action_screen as stocks, world_database


class StockActions(TestCase):
    def setUp(self):
        self.db=duckdb.connect()
        self.addCleanup(self.db.close)
        self.db.execute(world_database.DDL)
        self.days=["2025-01-06","2025-01-07","2025-01-08"]
        self.db.execute("""
            INSERT INTO receipts(id,market,code,kind,source_rows,intake_state) VALUES
              (1,'US','AAA','eod',3,'STORED'),(2,'US','AAA','div',1,'STORED'),
              (3,'US','AAA','splits',1,'STORED');
            INSERT INTO prices(id,session,open_price,high,low,close_price,adjusted_close,volume) VALUES
              (1,'2025-01-06',100,100,100,100,95,5),
              (1,'2025-01-07',98,98,98,98,98,5),
              (1,'2025-01-08',49,49,49,49,98,5);
            INSERT INTO distributions(id,ex_date,original_amount,currency)
              VALUES (2,'2025-01-07',5,'USD');
            INSERT INTO splits(id,ex_date,terms) VALUES (3,'2025-01-08','2/1');
        """)

    def check(self):
        return stocks.screen(self.db,self.days,["AAA"])["AAA"]

    def test_daily_path_and_split(self):
        result=self.check()
        self.assertTrue(result["reconciled"])
        self.assertTrue(result["closure_probe"]["passes"])
        self.assertFalse(result["research_authorized"])
        self.assertEqual(result["matching_conventions"],["backward"])
        self.assertEqual(result["action_counts"],dict(distributions=1,splits=1))
        self.db.execute("UPDATE prices SET adjusted_close=49 WHERE session='2025-01-08'")
        result=self.check()
        self.assertFalse(result["reconciled"])
        self.assertEqual(result["daily_breaches"],["2025-01-08"])

    def test_after_closure_fit_does_not_override_existing_check(self):
        self.days=["2025-01-17","2025-01-21","2025-01-22"]
        for old,new in zip(["2025-01-06","2025-01-07","2025-01-08"],self.days):
            self.db.execute("UPDATE prices SET session=? WHERE session=?",[new,old])
        self.db.execute("UPDATE distributions SET ex_date='2025-01-21'")
        self.db.execute("UPDATE splits SET ex_date='2025-01-22'")
        self.db.execute("UPDATE prices SET adjusted_close=100*93.0/98 WHERE session='2025-01-17'")
        result=self.check()
        self.assertTrue(result["closure_probe"]["passes"])
        self.assertFalse(result["reconciled"])

    def test_unresolved_terms_and_bad_prices(self):
        self.db.execute("UPDATE splits SET ex_date='2025-01-07'")
        self.assertIn("ambiguous share basis",self.check()["blockers"][0])
        self.db.execute("UPDATE distributions SET currency='EUR'")
        self.assertIn("Invalid distributions",self.check()["blockers"][0])
        self.db.execute("UPDATE prices SET open_price=NULL")
        self.assertIn("Invalid price or volume",self.check()["blockers"])
        self.db.execute("INSERT INTO prices SELECT * FROM prices")
        self.assertIn("Missing, duplicated or off-calendar prices",self.check()["blockers"])

    def test_cash_exceeding_current_close_has_no_closure_estimate(self):
        self.db.execute("UPDATE distributions SET original_amount=99")
        check=self.check()
        self.assertEqual(check["closure_exclusion"],"nonpositive_current_basis")
        self.assertNotIn("closure_probe",check)

    def test_receipt_claiming_more_bars_than_delivered(self):
        self.db.execute("UPDATE receipts SET source_rows=4 WHERE kind='eod'")
        self.assertIn("Incomplete eod receipt", self.check()["blockers"])

    def test_missing_and_empty_receipts(self):
        self.db.execute("DELETE FROM splits")
        self.assertIn("Incomplete splits rows",self.check()["blockers"])
        self.db.execute("UPDATE receipts SET source_rows=0 WHERE id=3")
        self.assertEqual(self.check()["empty_endpoints"],["splits"])
        result=stocks.screen(self.db,self.days,["AAA","BBB"])
        self.assertFalse(result["BBB"]["reconciled"])
        self.assertIn("Expected exactly one div receipt",result["BBB"]["blockers"])
        with self.assertRaises(ValueError):
            stocks.screen(self.db,self.days,["AAA","AAA"])
        with self.assertRaises(ValueError):
            stocks.screen(self.db,self.days[::2],["AAA"])
