from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import patch
import duckdb

from quantlab import local_history as reader


class LocalHistory(TestCase):
    def setUp(self):
        self.db = self.enterContext(duckdb.connect(":memory:"))
        self.db.execute(reader.world.DDL)
        self.db.execute("""
            INSERT INTO listings VALUES (1,'US','active',0,'X','Example','NYSE','USD','ETF','id',true);
            INSERT INTO receipts VALUES
              (2,'eod US X','eod','US','X','a',4,'REVIEW','{}','',''),
              (3,'div US X','div','US','X','b',2,'STORED','{}','',''),
              (4,'splits US X','splits','US','X','c',1,'STORED','{}','','');
            INSERT INTO prices VALUES
              (2,0,'2024-12-31',5,5,5,5,5,1),
              (2,1,'2025-01-02',5,5,5,5,5,0),
              (2,2,'2025-01-03',0,0,0,0,0,0),
              (2,3,'2025-01-06',5,5,5,5,5,2);
            INSERT INTO distributions VALUES
              (3,0,'2024-12-30','USD',1,1,NULL,NULL,NULL,NULL),
              (3,1,'2025-01-02','USD',1,1,NULL,NULL,NULL,NULL);
            INSERT INTO splits VALUES (4,0,'2025-01-02','2/1');
        """)
        self.enterContext(patch.object(reader.pilot, 'open_panel',return_value=nullcontext(self.db)))

    def test_ex_date_bounds_and_no_fill(self):
        with reader.session(['X']) as query:
            data=query('2024-12-31','2025-01-02')
            self.assertEqual([len(data[k]) for k in ('prices','dividends','splits')],[2,1,1])
            self.assertFalse(data['research_authorized'])
            summary=reader.coverage(data)['X']
            self.assertEqual((summary['covered_periods'],summary['positive_volume_periods']),(1,0))
            longer=query('2024-12-31','2025-01-06')
            self.assertEqual(len(longer['prices']),3)
            self.assertEqual(reader.coverage(longer)['X']['missing_or_invalid'],1)
            self.assertEqual(reader.coverage(longer)['X']['covered_periods'],0)
            with self.assertRaises(ValueError):
                query('2025-01-01','2025-01-06')

    def test_duplicate_day(self):
        self.db.execute("INSERT INTO prices SELECT * FROM prices WHERE ordinal=0")
        with reader.session(['X']) as query:
            self.assertEqual(reader.coverage(query('2024-12-31','2025-01-02'))['X']['covered_periods'],0)

    def test_ambiguity_and_rejects(self):
        self.db.execute("INSERT INTO listings SELECT * FROM listings")
        with self.assertRaisesRegex(ValueError,'ambiguous'),reader.session(['X']):
            pass
        self.db.execute("INSERT INTO rejects VALUES (2,1,'bad date')")
        with self.assertRaisesRegex(ValueError,'Unassigned'),reader.session(['X']):
            pass
