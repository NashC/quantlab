import unittest

import duckdb

from quantlab.gold_repair_impact import cash_support


class CashSupportTests(unittest.TestCase):
    def test_every_gap_needs_evidence(self):
        with duckdb.connect() as db:
            db.execute("""create table gaps as select * from (values
                (2,0,1),(2,0,2),(3,0,1),(4,0,1)) t(id,k,i)""")
            db.execute("""create table events as select * from (values
                ('US',2,date '2019-01-02','issuer'),
                ('US',2,date '2019-01-03','archive'),
                ('US',3,date '2019-01-02','issuer')) t(market,id,ex_date,status)""")
            db.execute("""create table saved as select market,id,ex_date,day(ex_date)-1 i,
                0.0::double ret,1 amount,9 px,10 prior_px from events""")
            days=['2019-01-01','2019-01-02','2019-01-03']
            self.assertEqual(cash_support(db,'US',days,{(2,0),(3,0),(4,0)}),
                             {'issuer':1,'archive':2})
            self.assertEqual(cash_support(db,'TO',days,{(2,0)}),{'issuer':0,'archive':0})
