import unittest
import duckdb
from quantlab import stock_removal_identity as identity, world_database


class RemovalTests(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(duckdb.connect())
        self.db.execute(world_database.DDL)
        self.db.execute("""
            INSERT INTO listings(market,code,asset_class,isin,addressable) VALUES
              ('US','A','Common Stock','US0378331005',true), ('US','B','Common Stock','ISINB',true),
              ('US','C','Common Stock','ISINB',true), ('US','D','Common Stock',NULL,true),
              ('US','E','Common Stock','ISINE',true), ('US','e','ETF',NULL,false);
            INSERT INTO receipts(id,code,kind,market) VALUES (1,'A','eod','US');
            INSERT INTO prices(id,session,close_price,volume) VALUES
              (1,'2023-12-29',10,100), (1,'2024-01-02',11,99), (1,'2024-01-02',11,99);
        """)
        self.events = [dict(symbol=s,effective="2024-01-02",source="notice",
                            merger_filing=None,exchange_notice=None) for s in "ABDEF"]

    def test_directory_cannot_establish_dated_identity(self):
        result = identity._audit(self.db,self.events)
        self.assertEqual(result["counts"],dict(unique_directory_lead=1, shared_isin=1,
                         missing_isin=1, ambiguous_symbol=1, missing_symbol=1))
        self.assertEqual(result["transition_counts"],{"observed to duplicate":1,"missing to missing":4})
        self.assertEqual(result["rows"][0]["prior_session"],"2023-12-29")
        self.assertTrue(all(not r["bookable"] and r["dated_security_id"] is None for r in result["rows"]))

    def test_single_invalid_identifier_is_not_a_lead(self):
        self.db.execute("UPDATE listings SET isin='US0378331006' WHERE code='A'")
        self.assertEqual(identity._audit(self.db,self.events)["counts"]["invalid_isin"],1)

    def test_duplicate_removal_blocked(self):
        with self.assertRaisesRegex(ValueError,"Repeated removal"):
            identity._audit(self.db,self.events*2)
