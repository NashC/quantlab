import unittest

import duckdb

from quantlab.gold_distribution_grid import unresolved, verify_account


class DistributionGrid(unittest.TestCase):
    def test_trade_boundaries_and_exits_stay_blocked(self):
        book = {"a":{0:[(1,"X",3)]}, "b":{0:[(1,"X",3)]}}
        marks = {(1,i):.1 for i in (0,1,4)}
        with duckdb.connect() as db:
            db.execute("""create table raw as select * from (values
                (1,2,false,0,1),(1,3,false,1,12)) b(id,i,recovered,volume,status)""")
            def check(last):
                return unresolved(db,book,[0],4,{1:{}},{"last":{"1":last}},marks)
            self.assertEqual(check(4), {"entry":1,"boundary":1,"no volume":1,"status 12":1})
            self.assertEqual(check(1), {"entry":1,"ended":1})

    def test_initial_cost_and_account_drift(self):
        item = dict(orders={"day":{"ids":{"1":"a","2":"b","3":"c"}}})
        verify_account(["day"],item,{"path":[1/1.0005]})
        with self.assertRaisesRegex(ValueError,"balance mismatch"):
            verify_account(["day"],item,{"path":[1.]})
