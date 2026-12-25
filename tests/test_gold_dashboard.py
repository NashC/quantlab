import unittest

import duckdb

from quantlab.gold_dashboard import coverage, sector_check


class DashboardChecks(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect()
        self.addCleanup(self.db.close)
        self.db.sql("""create table gold as select 'US' market, 'ETF' asset_class,
          'USD' currency, 1 id, 'SPY' code, '' cash_flag, 1 k, 10.0 px,
          date '2019-12-31' as signal, date '2020-01-02' as fill""")
        self.db.sql('create table tape as select 1 id, 0 i, 10.0 px')
        self.days = ['2019-12-31','2020-01-02']

    def test_no_future_price_required(self):
        rows = sector_check(self.db,self.days)
        self.assertEqual(len(rows),60)
        self.assertEqual(rows[48][:3], ['2020-01',1,0])
        self.db.sql('insert into tape values (1,1,11)')
        self.assertEqual(sector_check(self.db,self.days)[48][:3], ['2020-01',1,1])

    def test_wrong_prior_rejected(self):
        self.db.sql('update tape set px=9')
        with self.assertRaises(ValueError):
            sector_check(self.db,self.days)

    def test_flagged_month_interrupts_history(self):
        self.db.sql("""create or replace table gold as select * exclude(fill),
            m::date as fill from gold, generate_series(date '2016-01-01',
                date '2020-12-01',interval 1 month) as dates(m)""")
        self.assertEqual(coverage(self.db)[0][2:], (1,60,60,1,0,1))
        self.db.sql("update gold set cash_flag='review' where fill=date '2019-02-01'")
        self.assertEqual(coverage(self.db)[0][2:], (1,60,59,0,0,1))

    def test_ticker_reuse_in_another_month_is_not_continuous(self):
        self.db.sql("""insert into gold select * replace
          (2 as id, 2 as k, date '2020-01-02' as signal, date '2020-02-03' as fill)
          from gold""")
        self.db.sql('insert into tape values (2,1,10)')
        with self.assertRaises(ValueError):
            sector_check(self.db,self.days+['2020-02-03'])
