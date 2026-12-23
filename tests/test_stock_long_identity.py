from unittest import TestCase
from unittest.mock import patch

import duckdb

from quantlab import stock_long_identity as identity, world_database
from quantlab.stock_notices import NOTICES


class LongIdentityTests(TestCase):
    def setUp(self):
        self.db = db = duckdb.connect()
        self.addCleanup(db.close)
        db.execute(world_database.DDL)
        codes = list(identity._COVERS)
        for i, kind in enumerate(("active", "delisted")):
            db.execute("""INSERT INTO receipts
                (id,job,kind,market,sha256,source_rows,intake_state)
                VALUES (?,?,?,'US',?,?,'STORED')""",
                [i, kind+" US", kind, identity._DIRECTORIES[kind], 1 if i else len(codes)])
        db.execute("""INSERT INTO listings(id,market,population,ordinal,code)
                      VALUES (1,'US','delisted',0,'OTHER')""")
        for ordinal, code in enumerate(codes):
            _, name, venue, isin, *_ = identity.cohort.IDENTITIES[code]
            db.execute("""INSERT INTO listings VALUES
                (0,'US','active',?,?,?,?,'USD',?,?,TRUE)""",
                [ordinal, code, name or "SPDR", venue, "ETF" if code == "SPY" else "Common Stock", isin])
        db.execute("""INSERT INTO receipts(id,kind,market,code) VALUES (2,'splits','US','PANW')""")
        db.execute("INSERT INTO splits VALUES (2,0,'2024-12-16','2.000000/1.000000')")

    def test_audit_never_promotes_membership(self):
        rows = identity.verify(self.db, identity._COVERS, ["2025-12-31"])
        self.assertEqual(len(rows), 8)
        self.assertIsNone(rows["SPY"]["membership"])
        self.assertEqual(rows["ABNB"]["share_class"], "Class A")
        self.assertEqual(rows["BLDR"]["retrospective_audit"]["additional_listing"]["since"],
                         "2025-08-12")
        for code, row in rows.items():
            self.assertFalse(row["continuing_membership_verified"])
            self.assertFalse(row["research_authorized"])
            if code != "SPY":
                self.assertEqual(row["membership"]["gaps"]["unverified_quarters"], ["2025-06-23"])
                self.assertLess(row["known_by"], row["membership"]["events"][0]["announced"])

    def test_block_ambiguous_incomplete_and_different_split(self):
        for change in ("UPDATE listings SET isin='US0090661010' WHERE code='OTHER'",
                       "DELETE FROM listings WHERE code='OTHER'",
                       "DELETE FROM splits", "UPDATE listings SET venue='NYSE' WHERE code='ABNB'",
                       "UPDATE receipts SET sha256='unknown' WHERE id=0"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.db.execute("BEGIN")
                try:
                    self.db.execute(change)
                    identity.verify(self.db, ["ABNB", "PANW"], ["2025-12-31"])
                finally:
                    self.db.execute("ROLLBACK")

    def test_unverified_notice_and_bad_window(self):
        with patch.dict(NOTICES["2023-03-20"], verified=False), self.assertRaises(ValueError):
            identity.verify(self.db, ["FICO"], ["2023-12-29"])
        for codes, days in ((["FICO"], ["2023-12-29", "2024-01-03"]), (["FICO"], ["2023-12-28"]),
                            (["OTHER"], ["2024-01-02"]), (["BX", "BX"], ["2024-01-02"])):
            with self.assertRaises(ValueError):
                identity.verify(self.db, codes, days)
