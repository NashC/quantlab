from unittest import TestCase

import duckdb

from quantlab import dated_additions as pilot, world_database


class DatedAdditionTests(TestCase):
    def setUp(self):
        self.db = duckdb.connect()
        self.addCleanup(self.db.close)
        self.db.execute(world_database.DDL)
        self.db.executemany("""
            INSERT INTO listings(market,code,name,venue,isin,asset_class,currency,addressable,population)
            VALUES ('US',?,?,?,?,'Common Stock','USD',true,'active')
        """, [(ticker, *row[:3]) for ticker, row in pilot.EVIDENCE.items()])

    def test_scope_and_chronology(self):
        rows = pilot.verify(self.db)
        self.assertEqual(set(rows), {"CRWD","KKR","GDDY"})
        for row in rows.values():
            self.assertTrue(row["eligible"])
            self.assertFalse(row["research_authorized"])
            self.assertEqual(len(row["sources"]), 4)
            self.assertLess(row["filing_date"], row["known_on"])
        for early in ("2024-06-07", "2024-06-19", "2024-06-15", "2024-06-1x", "2024-06-25"):
            self.assertFalse(pilot.verify(self.db,as_of=early)["KKR"]["eligible"])
        for outside in ("2024-06-21", "2024-06-25"):
            self.assertFalse(pilot.verify(self.db,session=outside)["KKR"]["eligible"])
        self.assertTrue(pilot.verify(self.db,as_of="2024-06-10")["KKR"]["eligible"])

    def test_reused_and_missing_symbols_fail_closed(self):
        self.db.execute("INSERT INTO listings SELECT * FROM listings WHERE code='GDDY'")
        self.db.execute("DELETE FROM listings WHERE code='KKR'")
        self.db.execute("UPDATE listings SET population='delisted' WHERE code='CRWD'")
        results = pilot.verify(self.db)
        self.assertFalse(results["KKR"]["eligible"])
        self.assertFalse(results["GDDY"]["eligible"])
        self.assertTrue(results["CRWD"]["eligible"])

    def test_shared_identifier_and_different_listing_block(self):
        self.db.execute("""
            INSERT INTO listings(market,code,isin) VALUES ('US','NEW',' us48251w1045 ');
            UPDATE listings SET venue='NYSE' WHERE code='CRWD';
            UPDATE listings SET name='Other issuer' WHERE code='GDDY';
        """)
        self.assertFalse(any(row["eligible"] for row in pilot.verify(self.db).values()))
