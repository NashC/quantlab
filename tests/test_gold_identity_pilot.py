from unittest import TestCase

import duckdb

from quantlab.gold_identity_pilot import measure


class IdentityTests(TestCase):
    def test_lagged_choice_does_not_switch_to_surviving_peer(self):
        with duckdb.connect() as db:
            db.execute("""create table gold as select market,id,'ABCDEFGHIJKL' isin,
                'ETF' asset_class,unit as currency,trade::date-1 as signal,
                trade::date as fill,lines as isin_lines,'' cash_flag from (values
                 ('AA',1,'USD','2020-01-03',2),('BB',2,'USD','2020-01-03',2),
                 ('BB',2,'USD','2020-02-03',1),('BB',2,'USD','2020-03-03',2),
                 ('AA',1,'USD','2020-03-03',2),('AA',1,'GBP','2020-04-03',1)
                ) t(market,id,unit,trade,lines)""")
            self.assertEqual(measure(db),dict(baseline=2,lagged=1,gained=1,lost=2))
            self.assertEqual(db.sql("select id,month(fill) from decisions where lagged").fetchall(),[(2,3)])

            db.execute("insert into gold select * from gold limit 1")
            with self.assertRaises(ValueError):
                measure(db)
