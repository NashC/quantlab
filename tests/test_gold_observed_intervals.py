import unittest

import duckdb

from quantlab.gold_exchange_check import classify
from quantlab.gold_observed_intervals import monthly


class EndpointTests(unittest.TestCase):
    def test_no_interpolation(self):
        with duckdb.connect() as db:
            db.execute("""create table gold as select 'SW' market,1 id,0 k,'' cash_flag,1 isin_lines;
              create table actions(id int,ex_date date);
              create table raw as select *,false recovered,false unmatched from (values
                 (1,0,100,100,9,10),(1,1,100,100,2,0),(1,2,110,110,2,10),(1,3,110,110,9,10))
                 t(id,i,px,adj,status,volume);
              create table tape as select id,i,px,0.0 ret from raw where status=9""")
            def run():
                return monthly(db,"SW",["2019-01-02","2019-01-03","2019-01-04","2019-01-07"])[0]
            self.assertAlmostEqual(run()[0]["period_return"],.10)
            db.execute("insert into raw values(1,4,110,110,9,10,false,false); insert into tape values(1,4,110,.1)")
            self.assertEqual(monthly(db,"SW",["2019-01-02","2019-01-03","2019-01-04","2019-01-07","2019-01-08"])[0],[])
            db.execute("delete from raw where i=4; delete from tape where i=4")
            db.execute("update raw set px=101 where i=1")
            self.assertEqual(run(),[])
            db.execute("delete from raw where i=1; update raw set status=3 where i=2")
            self.assertEqual(run()[0]["kind"],"absent")
            db.execute("insert into actions values(1,'2019-01-04')")
            self.assertEqual(run(),[])

    def test_missing_match_is_not_a_suspension(self):
        self.assertNotEqual(classify(None,10),classify((10,0),10))
        self.assertEqual(classify((10,1),None),"strict gap with exchange trade")
        self.assertEqual(classify((10,1),12),"basis review")

    def test_invalid_exchange_values(self):
        for quote in ((-1,3),(10,-1)):
            with self.assertRaisesRegex(ValueError,"Invalid exchange"):
                classify(quote,10)
