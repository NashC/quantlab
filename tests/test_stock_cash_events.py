from decimal import Decimal
from unittest import TestCase

import duckdb

from quantlab import stock_cash_events as cash
from quantlab.world_database import DDL


class CashTests(TestCase):
    def setUp(self):
        self.db = self.enterContext(duckdb.connect(":memory:"))
        self.db.execute(DDL)
        self.db.execute("""INSERT INTO receipts
            (id,job,kind,market,code,sha256,source_rows,intake_state,issues) VALUES
            (1,'div US EME','div','US','EME',repeat('a',64),1,'STORED','{}'),
            (2,'splits US EME','splits','US','EME',repeat('b',64),0,'REVIEW','{"empty":1}')""")
        self.db.execute("""INSERT INTO distributions VALUES
            (1,0,'2025-10-15','USD',0.25,0.125,'2025-10-03','2025-10-15',
             '2025-10-30','Quarterly')""")
        self.days = ["2025-10-14","2025-10-15","2025-10-16"]

    def extract(self):
        return cash.extract(self.db,["EME"],self.days)

    def test_raw_amount_no_lookahead_and_no_ex_day_buyer_credit(self):
        events = self.extract()
        self.assertEqual(events[0]["amount"],"0.25")
        self.assertEqual(events[0]["source"],"a"*64)
        self.assertEqual(cash.apply({"EME":20},0,events,"2025-09-22"),
                         cash.apply({"EME":20},0,[],"2025-09-22"))
        self.assertEqual(cash.apply({},0,events,"2025-10-15")["receivables"],[])
        with self.assertRaises(ValueError):
            cash.apply({"EME":1},0,[dict(events[0],amount="1")],"2025-10-15")

    def test_entitlement_survives_sale_and_settles_once(self):
        events = self.extract()
        r = cash.apply({"EME":"2.5"},1,events,"2025-10-15")
        self.assertEqual(r["cash"],1)
        self.assertEqual(r["receivables"][0]["amount"],Decimal("0.625"))
        forged = dict(r["receivables"][0])
        forged["event"] = dict(forged["event"],settlement="2025-10-16")
        with self.assertRaises(ValueError):
            cash.apply({},1,events,"2025-10-16",receivables=[forged])
        for day,balance in [("2025-10-29","1"),("2025-10-30","1.625"),("2025-10-31","1.625")]:
            r = cash.apply({},r["cash"],events,day,receivables=r["receivables"])
            self.assertEqual(r["cash"],Decimal(balance))
        self.assertEqual(r["receivables"],[])

    def test_weekend_due_and_declaration_distinct_from_public_date(self):
        erie = cash._event("ERIE","2024-10-07","a"*64)
        self.assertGreater(erie["known_on"],erie["declared"])
        event = cash._event("WSM","2025-04-17","a"*64)
        result = cash.apply({"WSM":100},0,[event],"2025-04-17")
        claims = result["receivables"]
        self.assertEqual(cash.apply({},0,[],"2025-05-23",receivables=claims)["cash"],0)
        self.assertEqual(cash.apply({},0,[],"2025-05-27",receivables=claims)["cash"],66)

    def test_mismatched_missing_and_ambiguous_evidence(self):
        for sql in [
            "UPDATE distributions SET ordinal=4",
            "UPDATE distributions SET payable=NULL",
            "UPDATE distributions SET declared='2025-10-16'",
            "UPDATE distributions SET currency='CAD'",
            "UPDATE distributions SET original_amount=0.125",
            "UPDATE distributions SET ex_date='2025-10-16'",
            "DELETE FROM receipts WHERE id=2",
            "DELETE FROM distributions",
            "INSERT INTO rejects VALUES (1,1,'invalid')",
            """UPDATE receipts SET source_rows=2 WHERE id=1;
               INSERT INTO distributions SELECT * REPLACE(1 AS ordinal) FROM distributions""",
            """UPDATE receipts SET source_rows=1, intake_state='STORED',issues='{}' WHERE id=2;
               INSERT INTO splits VALUES (2,0,'2025-10-15','2/1')""",
        ]:
            with self.subTest(sql=sql):
                self.db.execute("BEGIN")
                try:
                    self.db.execute(sql)
                    with self.assertRaises(ValueError):
                        self.extract()
                finally:
                    self.db.execute("ROLLBACK")
