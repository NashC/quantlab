from decimal import Decimal as D
from unittest import TestCase

import duckdb

from quantlab import stock_event_review as review


class EventTests(TestCase):
    def test_window_boundaries_and_flags(self):
        rows=[("01",0,True),("02",0,False),("03",15,False),("04",0,True)]
        days=["02","03"]
        r=review.localize(rows,days,{"zero_volume":3})
        self.assertEqual((r["earlier"],r["in_window"],r["later"],r["flat_zeros"]),(1,1,1,2))
        for bad in ({"zero_volume":1},{"zero_volume":3,"extra":1},{}):
            with self.assertRaises(ValueError):
                review.localize(rows,days,bad)
        for bad in (rows[:-1]+[rows[-1]]*2, rows[:2]+rows[3:], [("01",-1,True)]+rows[1:]):
            with self.assertRaises(ValueError):
                review.localize(bad,days,{"zero_volume":3})

    def test_identity_alias_remains_visible(self):
        with duckdb.connect(":memory:") as db:
            db.execute("""CREATE TABLE listings AS SELECT * FROM (VALUES
                ('US','CRH','ID','NYSE','USD'),('US','CRHCF','ID','PINK','USD'))
                t(market,code,isin,venue,currency)""")
            self.assertEqual(review.aliases(db,"CRH","ID"),[dict(code="CRHCF",venue="PINK")])
            with self.assertRaises(ValueError):
                review.aliases(db,"CRH","OTHER")

    def test_duplicate_child_cannot_be_hidden_by_zero_volume(self):
        with duckdb.connect() as db:
            db.execute("""CREATE TABLE receipts AS SELECT 1 id,'SEG' code;
                CREATE TABLE prices AS SELECT 1 id,date '2024-08-01' AS session,
                10 open_price, 8 low, 11 high, 10 close_price, 1 volume;
                INSERT INTO prices SELECT * REPLACE (0 AS volume) FROM prices""")
            with self.assertRaisesRegex(ValueError,"child price"):
                review.spin(db,("HHH","2024-08-01"))

    def test_child_valuation_not_parent_split(self):
        first=review.mark(("FNF","2022-12-01"),D(100))
        second=review.mark(("FNF","2025-12-17"),D(100))
        self.assertEqual(D(first["gross_value_usd"]),D("6.8"))
        self.assertEqual(D(second["gross_value_usd"]),D("6.52"))
        self.assertEqual(D(review.mark(("HHH","2024-08-01"),D(9))["gross_value_usd"]),1)
        self.assertEqual(D(review.mark(("FWONA","2023-07-20"),D(10))["gross_value_usd"]),
                         D("0.28960604"))
        self.assertFalse(first["bookable"])
        with self.assertRaises(ValueError):
            review.mark(("FNF","2025-12-17"),D(0))
