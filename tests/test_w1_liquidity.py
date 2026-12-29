import unittest
import duckdb
from quantlab.worker3_liquidity import measure


class LiquidityTests(unittest.TestCase):
    def test_boundary_and_invalid_sessions(self):
        db = duckdb.connect()
        db.execute("""create table ratings as select id,60 k from range(1,6) a(id);
          create table bars as select id,i,10.0 px,
          case when i=60 then 0 when id=2 and i=0 then -1
               when id=5 then 99999 else 100000 end as traded_shares
          from ratings cross join range(61) b(i) where not(id=3 and i=0);
          insert into bars values(4,0,10,100000)""")
        measure(db)
        self.assertEqual(db.sql("select liquidity from screen order by id").fetchall(),
                         [(s,) for s in ['liquid','incomplete','incomplete','incomplete','below']])
