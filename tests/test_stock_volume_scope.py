import unittest

import duckdb

from quantlab.additions_pilot import _outside_volume_flags


class VolumeWindowTests(unittest.TestCase):
    def test_check_all_disclosures_against_exact_dates(self):
        with duckdb.connect() as db:
            db.execute("""
                CREATE TABLE receipts AS SELECT 1 id,'US' market,'X' code,'eod' kind;
                CREATE TABLE prices AS SELECT * FROM (VALUES (1,date '1999-01-04',0),
                    (1,date '2023-01-04',100),(1,date '2025-01-02',0)) p(id,session,volume)
            """)
            days=["2023-01-03","2023-01-05"]
            def check(flags):
                return _outside_volume_flags(db,"X",days,flags)
            self.assertTrue(check({"zero_volume":2}))
            db.execute("INSERT INTO prices SELECT * FROM prices WHERE session='1999-01-04'")
            self.assertFalse(check({"zero_volume":3}))
            db.execute("DELETE FROM prices WHERE rowid=3")
            for bad in ({"zero_volume":True},{"zero_volume":1},{"zero_volume":2,"other":1},{}):
                self.assertFalse(check(bad))
            for day in days+["2023-01-04"]:
                db.execute("INSERT INTO prices VALUES (1,?,0)",[day])
                self.assertFalse(check({"zero_volume":3}))
                db.execute("DELETE FROM prices WHERE session=? AND volume=0",[day])
