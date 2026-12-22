import sqlite3
import unittest
from contextlib import closing

from quantlab.quality_overlap import build, overlaps, severity


class ReviewTests(unittest.TestCase):
    def test_boundaries(self):
        def check(day, field="price", filled=True, passive=False):
            return overlaps(field, day, 1, 3, 5, 8, filled, passive)
        self.assertEqual(check(1), (True,False,False))
        self.assertFalse(any(check(1,"splits")))
        self.assertTrue(check(3)[0])
        self.assertFalse(any(check(3, passive=True)))
        self.assertFalse(any(check(4)))
        self.assertFalse(any(check(5,"dividends")))
        self.assertFalse(any(check(5,filled=False)))
        self.assertEqual(check(5), (False,True,True))
        self.assertEqual(check(6), (False,True,False))
        self.assertTrue(check(8,"dividends")[1])
        self.assertTrue(check(8)[2])
        self.assertFalse(any(check(9)))

    def test_precision(self):
        def gap(value):
            return severity("dividends",dict(archive="1",reference=value))
        self.assertEqual(gap("0.9995"),"small dividend gap")
        self.assertEqual(gap("1.000501"),"dividend gap")
        self.assertEqual(gap(None),"missing side")

    def test_deduplication_and_sale(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                ATTACH ':memory:' AS runs;
                ATTACH ':memory:' AS life;
                CREATE TABLE comparisons(code,field,session,evidence);
                INSERT INTO comparisons SELECT 'X','price',d,'{"archive":"1","reference":"2"}'
                  FROM (SELECT '2020-12-30' d UNION SELECT '2021-02-01'
                        UNION SELECT '2021-02-12' UNION SELECT '2021-02-16');
                CREATE TABLE instruments(code,identity);
                INSERT INTO instruments VALUES ('X','quarantine');
                CREATE TABLE runs.targets(scenario,planned,signal,fill,code,filled);
                INSERT INTO runs.targets VALUES
                  ('A','2021-01-04','2020-12-31','2021-01-04','X',1),
                  ('A','2021-02-01','2021-01-29','2021-02-01','X',1);
                CREATE TABLE life.holdings(scenario,code,fill,through,status);
                INSERT INTO life.holdings VALUES
                  ('A','X','2021-01-04','2021-02-01','normal'),
                  ('A','X','2021-02-01','2021-03-01','sale_before_exit');
            """)
            replay={"results":{"2011":{"A":{"exceptions":[("2021-02-12","X","announced_sale")]}}}}
            build(db,replay)
            self.assertEqual(db.execute("SELECT signal_prices,holding_prices,mark_prices FROM run_review").fetchone(),(1,2,2))
