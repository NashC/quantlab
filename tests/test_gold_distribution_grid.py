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

    def test_exit_cash_and_costs(self):
        days = ["2019-01-02", "2019-01-03"]
        start = 1/1.0005
        item = dict(orders={days[0]:{"ids":{"1":"a","2":"b","3":"c"}}},
                    events=[dict(day=days[1],effective=days[1],cash=12,price=10,id=1)],
                    values={"2":{1:-.2},"3":{1:0}})
        account = dict(path=[start,start], nav=start, cagr=start**365.25-1,
                       drawdown=1-start, turnover=0, fees=1-start,
                       volatility=(1-start)*126**.5)
        verify_account(days,item,account)
        with self.assertRaisesRegex(ValueError,"fees"):
            verify_account(days,item,dict(account,fees=0))
        item["events"][0]["effective"]="2019-01-04"
        with self.assertRaisesRegex(ValueError,"Ineligible exit"):
            verify_account(days,item,account)
