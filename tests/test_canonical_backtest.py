import unittest
from unittest.mock import patch
from quantlab.volume_basis import Basis
from fractions import Fraction

import duckdb

from quantlab import canonical_math, canonical_archive, archive_matrix


class CanonicalBacktest(unittest.TestCase):
    def test_cash_basis(self):
        self.assertEqual(canonical_math.gross(Fraction(100), 49, 1, 2), 1)
        self.assertEqual(canonical_math.discounted(50, 49, 1), 1)

    @patch("quantlab.volume_basis.frozen", new=lambda: {7: Basis("2020-12-31", [("2019-01-04","2/1")])})
    def test_fixed(self):
        days = ["2019-01-02", "2019-01-03"]
        with duckdb.connect() as db:
            db.execute("""CREATE TABLE universe AS SELECT 'ABC' code, 'NYSE' venue,
                    'USD' currency, 'US123' isin, 'listed' identity_status""")
            db.execute("""CREATE TABLE prices AS SELECT 7 id,'ABC' code, d AS session, p close_price,
                 100 adjusted_close, 50 volume, true AS valid, 0.0::DOUBLE economic,
                 0.0::DOUBLE vendor, 0 AS action, 9 AS status, NULL::DOUBLE cash, false recovered
                 FROM (VALUES (DATE '2019-01-02',100.),(DATE '2019-01-03',100.)) t(d,p)""")
            def emit(code, rows):
                self.assertEqual(code, "ABC")
                self.assertEqual(len(archive_matrix._column(rows, days)), 16)
            self.assertEqual(canonical_archive.screen(db, days, emit)[0]["state"], "READY")
            for query in ("UPDATE prices SET status=12",
                          "UPDATE prices SET status=9,recovered=true",
                          "UPDATE prices SET recovered=false; UPDATE universe SET identity_status='quarantine'"):
                db.execute(query)
                self.assertEqual(canonical_archive.screen(db, days, self.fail)[0]["state"], "BLOCKED")
