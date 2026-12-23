from unittest import TestCase
from unittest.mock import patch

import duckdb

from quantlab import stock_evidence_review as review, world_database


class StockEvidenceTests(TestCase):
    def setUp(self):
        self.days = ["2025-01-02","2025-01-03","2025-01-06"]
        self.item = dict(market="US",asset_class="Common Stock",code="ABC",isin="ID",venue="NYSE",
                         quote_unit="USD",population="delisted",gate="needs_action_and_lifecycle_review",
                         observations=3,missing=0,invalid_or_extra=0,duplicate_or_extra=0,review_receipts=0,
                         source_block=False,calendar="XNYS",receipts=[1,1,1])
        self.report = dict(schema=2,state="SCREEN_ONLY",research_authorized=False,eligible_for_backtest=False,
                           listings=1,rows=[self.item],window={},calendars=dict(XNYS=self.days),
                           totals={"US/Common Stock":{self.item["gate"]:1}})

    def test_pin_and_scope(self):
        with patch.object(review.rotation_dates,"sessions",return_value=self.days):
            self.assertEqual(review.cohort(self.report)[1],{"ABC":self.item})
            for field,value in (("isin"," "),("venue","UNKNOWN")):
                with self.assertRaisesRegex(ValueError,"candidates"):
                    review.cohort(dict(self.report,rows=[dict(self.item,**{field:value})]))
            self.item["duplicate_or_extra"]=1
            with self.assertRaisesRegex(ValueError,"candidates"):
                review.cohort(self.report)
            self.report["listings"]=2
            with self.assertRaisesRegex(ValueError,"venue screen"):
                review.cohort(self.report)

    def test_later_trading_and_payment_dates_never_establish_membership(self):
        with duckdb.connect() as db:
            db.execute(world_database.DDL)
            db.execute("""
                INSERT INTO listings (market,code,currency,venue,isin,population,addressable,asset_class)
                  VALUES ('US','ABC','USD','NYSE','ID','delisted',true,'Common Stock');
                INSERT INTO receipts (id,market,kind,code) VALUES
                  (1,'US','eod','ABC'),(2,'US','div','ABC');
                INSERT INTO prices (id,session,close_price,volume) VALUES (1,'2025-01-07',3,5);
                INSERT INTO distributions (id,ex_date,payable) VALUES
                  (2,'2025-01-02','bad'),(2,'2025-01-03','2025-01-06'),
                  (2,'2025-01-06','2025-01-08'),(2,'2025-01-06','bad'),
                  (2,'2025-01-06','2025-01-05'),(2,'2025-01-07','bad')
            """)
            details=review.lifecycle(db,{"ABC":self.item},self.days)
            self.assertTrue(details["ABC"]["observed_after_window"])
            db.execute("UPDATE listings SET isin='OTHER'")
            with self.assertRaisesRegex(ValueError,"listing changed"):
                review.lifecycle(db,{"ABC":self.item},self.days)
        result=review.combine(details,{"ABC":{"reconciled":True,"empty_endpoints":["splits"]}})
        self.assertEqual(result["summary"]["payments"],dict(deferred=1,after_window=1,undated=1,before_ex=1))
        self.assertIn("payment_dates",result["rows"]["ABC"]["needs"])
        self.assertIn("historical_membership",result["rows"]["ABC"]["needs"])
        self.assertIn("exit_timing_and_proceeds",result["rows"]["ABC"]["needs"])
        self.assertFalse(result["eligible_for_backtest"])
        with self.assertRaisesRegex(ValueError,"distribution counts"):
            review.combine(details,{"ABC":dict(reconciled=True,action_counts={"distributions":3})})
        with self.assertRaisesRegex(ValueError,"same cohort"):
            review.combine(details,{})
