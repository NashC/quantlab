import unittest
from unittest.mock import patch
import duckdb
from quantlab.volume_basis import register, Basis


class SplitVolumeTests(unittest.TestCase):
    def test_sql_ex_date_and_retrieval(self):
        basis = Basis("2026-01-01", [("2020-03-02","2/1"), ("2021-06-01","10/1"), ("2026-02-01","8/1")])
        with patch("quantlab.volume_basis.frozen", return_value={1:basis}), duckdb.connect() as db:
            register(db)
            rows = db.sql("""select px*volume/divisor from (values
                ('2020-02-28',100.,2000.), ('2020-03-02',50.,2000.)) t(d,px,volume)
                join split_intervals on d>=since and d<until_day""").fetchall()
            self.assertEqual(rows, [(10000.,),(10000.,)])
