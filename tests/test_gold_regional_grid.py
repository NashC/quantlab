import unittest

import duckdb

from quantlab.gold_regional_grid import select_scope
from quantlab.gold_return_repair import reconstruct


class RegionalTests(unittest.TestCase):
    def test_cross_listing(self):
        with duckdb.connect() as db:
            db.execute("""create table original as select * from (values
              ('SW','CHF','ABC123456789',1,3),('LSE','GBP','ABC123456789',1,3),
              ('LSE','GBP','ABC123456789',1,3),('SW','CHF','ABC123456789',2,1))
              x(market,currency,isin,fill,isin_lines)""")
            select_scope(db, False)
            self.assertEqual(db.sql("select count(*) from gold where isin_lines=1").fetchone(),(1,))
            select_scope(db, True)
            self.assertEqual(db.sql("select market from gold where isin_lines=1").fetchall(),
                             [("SW",),("SW",)])

    def test_no_trade_or_action_is_never_filled(self):
        with duckdb.connect() as db:
            db.execute("""create table raw as select *,false recovered,false unmatched from (values
                (1,0,100,100,9,10,0),(1,1,101,101,3,10,null),(1,2,101,101,9,10,0))
                t(id,i,px,adj,status,volume,ret);
                create table strict_marks as from raw where status=9;
                create table actions(id integer,ex_date date)""")
            days = ["2020-01-03","2020-01-06","2020-01-07"]
            self.assertAlmostEqual(reconstruct(db,days)[0][2],.01)
            db.execute("insert into actions values(1,'2020-01-05')")
            self.assertEqual(reconstruct(db,days),[])
            db.execute("delete from actions; update raw set volume=0 where i=1")
            self.assertEqual(reconstruct(db,days),[])
            db.execute("update raw set volume=10,status=13 where i=1")
            self.assertEqual(reconstruct(db,days),[])
            db.execute("""update raw set status=3 where i=1;
                          insert into raw select * from raw where i=1;
                          update raw set status=13 where rowid=3""")
            self.assertEqual(reconstruct(db,days),[])
            with self.assertRaisesRegex(ValueError, "calendar"):
                reconstruct(db,days[::-1])
