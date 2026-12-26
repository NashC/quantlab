from unittest import TestCase
from unittest.mock import patch

import duckdb

from quantlab.gold_monthly_coverage import build_paths, periods


class MonthlyExecution(TestCase):
    def test_exclusive_failure_reasons_include_sale_and_final_mark(self):
        days=["2019-12-31","2020-01-02","2020-01-03","2020-02-03","2020-02-04"]
        with duckdb.connect() as db:
            db.execute("""create table gold as select 'AA' market,id,'ETF' asset_class,
                'USD' currency,1 k,date '2020-01-02' as fill,date '2019-12-31' as signal,
                '' cash_flag,1 isin_lines,'ABCDEFGHIJKL' isin from range(1,6) t(id)""")
            db.execute("""create table tape as select id,i from range(1,6) a(id),range(1,4) b(i)
                        where (id,i) not in ((1,1),(1,2),(2,2),(3,3),(4,2),(4,3))""")
            with patch("quantlab.gold_monthly_coverage.periods",return_value=[(1,3,days[1],days[0])]):
                build_paths(db,"AA",dict(days=days,last={"4":1}))
            self.assertEqual(db.sql("select result,gaps from paths order by id").fetchall(),
                [("entry",2),("holding",1),("boundary",1),("ended",2),("complete",0)])

    def test_holdout_or_incomplete_calendar_rejected(self):
        for days in (["2020-11-30","2020-12-01"],["2020-12-31","2021-01-04"]):
            with self.assertRaises(ValueError):
                periods(days)

    def test_swapped_dates_and_duplicate_rows_block_reconciliation(self):
        from quantlab.gold_holding_batch import compare
        with duckdb.connect() as db:
            db.execute("create table expected as select * from (values (1,2),(2,3)) t(id,i)")
            db.execute("create table actual as from expected order by id desc")
            compare(db,"actual","expected")
            db.execute("update actual set i=5-i")
            with self.assertRaisesRegex(ValueError,"Coverage rows"):
                compare(db,"actual","expected")
            db.execute("insert into actual select * from expected")
            with self.assertRaisesRegex(ValueError,"Coverage rows"):
                compare(db,"actual","expected")
