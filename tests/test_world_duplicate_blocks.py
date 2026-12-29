import unittest
from datetime import date, timedelta

import duckdb

from quantlab import world_database, world_duplicate_blocks, world_quality


class DuplicateBlockTests(unittest.TestCase):
    def test_requires_matching_dates_varied_ohlc_and_verified_projection(self):
        db = self.enterContext(duckdb.connect())
        world_database.initialize(db, "test")
        for receipt, (market, code) in enumerate(
            (("US", "A"), ("US", "B"), ("TO", "A"), ("US", "SHIFTED"),
             ("US", "DIFFERENT"), ("US", "FLAT1"), ("US", "FLAT2"), ("US", "DUPLICATE_DATE")), 1
        ):
            db.execute("INSERT INTO receipts(id,job,kind,market,code) VALUES (?,?,'eod',?,?)",
                       [receipt, f"eod {market} {code}", market, code])
            prices = []
            for ordinal in range(40):
                day = date(2025, 1, 2) + timedelta(days=ordinal + (code == "SHIFTED"))
                if code == "DUPLICATE_DATE" and ordinal == 39:
                    day -= timedelta(days=1)
                price = 100 if code.startswith("FLAT") else 100 + ordinal
                volume = 1 if code == "DIFFERENT" and ordinal == 10 else 0
                prices.append((receipt, ordinal, day, price, price, price, price, price + receipt, volume))
            db.executemany("INSERT INTO prices VALUES (?,?,?,?,?,?,?,?,?)", prices)

        db.execute("UPDATE checkpoint SET responses=8, table_checks=?", [world_database.table_checks(db)])
        saved = db.execute("SELECT * FROM checkpoint").fetchone()
        lineage, _ = world_quality.receipt_lineage(db)
        quality = dict(projection_verified=True, report_version=world_quality.VERSION, checkpoint=dict(
            vintage=saved[0], schema=saved[1], screen_version=saved[2], responses=saved[3], source_sha256=saved[4],
            projection_key=world_database._projection_key(saved), receipt_lineage_sha256=lineage))
        whole = world_duplicate_blocks.scan(db, quality, 2025, 2025)
        only_us = world_duplicate_blocks.scan(db, quality, 2025, 2025, "US")
        self.assertEqual(whole["counts"], dict(groups=1, addresses=4, matched_observations=160))
        self.assertEqual(only_us["counts"], dict(groups=1, addresses=3, matched_observations=120))
        group, = only_us["groups"]
        self.assertEqual([p["code"] for p in group["members"]], ["A", "B", "DIFFERENT"])
        with self.assertRaisesRegex(ValueError, "current replay-verified"):
            world_duplicate_blocks.scan(db, dict(quality, projection_verified=False), 2025, 2025)
        changed = dict(quality, checkpoint=dict(quality["checkpoint"], receipt_lineage_sha256="0" * 64))
        with self.assertRaisesRegex(ValueError, "different receipt history"):
            world_duplicate_blocks.scan(db, changed, 2025, 2025)
        db.execute("UPDATE prices SET volume=2 WHERE id=1 AND ordinal=1")
        with self.assertRaisesRegex(ValueError, "Projection table checks failed"):
            world_duplicate_blocks.scan(db, quality, 2025, 2025)

    def test_bad_range_filtered_without_erasing_matching_window(self):
        with duckdb.connect() as db:
            world_database.initialize(db,"test")
            db.execute("""INSERT INTO receipts(id,job,kind,market,code) VALUES
                (1,'eod US A','eod','US','A'),(2,'eod US B','eod','US','B');
                INSERT INTO prices SELECT id,i,DATE '2019-03-15'+i::INT,100+i,
                CASE WHEN i=20 THEN 1 ELSE 100+i END,100+i,100+i,100+i,id*100
                FROM receipts CROSS JOIN range(63) t(i)""")
            match,=world_quality.rows(db,world_duplicate_blocks.MATCHES,
                [date(2019,3,15),date(2019,6,1),None,None])
            self.assertEqual(match["observations"],62)
