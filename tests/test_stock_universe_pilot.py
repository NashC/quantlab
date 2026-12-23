from decimal import Decimal, localcontext
from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import patch

import duckdb

from quantlab import stock_archive_actions, stock_archive_screen, stock_universe_pilot as pilot
from quantlab import world_database, world_quality


class PilotTests(TestCase):
    @classmethod
    def setUpClass(cls):
        db = cls.db = duckdb.connect()
        cls.addClassCleanup(db.close)
        cls.days = stock_archive_screen.sessions()
        db.execute(world_database.DDL)
        db.execute("""
            INSERT INTO listings (id,market,asset_class,population,code,isin,currency,venue,addressable)
            SELECT 1+(i%2),'US','Common Stock',IF(i%2=0,'active','delisted'),
                   IF(i=105,'SPY','X'||i),'US'||i,'USD','NASDAQ',true FROM range(106) t(i);
            INSERT INTO receipts(id,market,job,kind,sha256) VALUES
                (1,'US','active US','active',repeat('a',64)),(2,'US','delisted US','delisted',repeat('b',64));
            INSERT INTO receipts(id,market,code,kind,job,sha256,source_rows,intake_state,issues)
            SELECT row_number() OVER (ORDER BY code,kind)+2,'US',code,kind,kind||' US '||code,
                repeat('c',64), IF(kind='eod',503,0),IF(kind='eod','STORED','REVIEW'),
                IF(kind='eod','{}','{"empty":1}')
            FROM listings CROSS JOIN (VALUES ('eod'),('div'),('splits')) k(kind);
        """)
        db.execute("""INSERT INTO prices(id,session,open_price,high,low,close_price,adjusted_close,volume)
            SELECT id,unnest(?::DATE[]),10,11,9,10.0000000000000001,10.0000000000000001,
                   100000000000000.0000000000000001 FROM receipts WHERE kind='eod'""", [cls.days])
        cls.lineage = world_quality.receipt_lineage(db)[0]
        stock_archive_screen._prepare(db, cls.days)
        stock_archive_actions.classify(db)
        db.execute("UPDATE stock_action_review SET action_state='UNRESOLVED' WHERE code='X0'")

    def setUp(self):
        self.db.begin()
        self.addCleanup(self.db.rollback)
        self.enterContext(patch.object(pilot.pilot_projection, "LINEAGE", self.lineage))

    def test_exact_selection_and_wealth_free_ranking(self):
        with localcontext() as ctx:
            ctx.prec = 4
            result = pilot.build(self.db, self.days)
        json.dumps(result, allow_nan=False)
        expected = sorted(range(1,105), key=lambda i: sha256(
            f"stock-universe-pilot-v1\nX{i}\nUS{i}\n".encode()).digest())[:100]
        self.assertEqual(result["members"], [f"X{i}" for i in expected])
        self.assertFalse(result["research_authorized"])
        self.assertEqual(result["counts"]["eligible"], 104)
        self.assertEqual(result["counts"]["selected_delisted"], sum(i%2 for i in expected))
        for code in result["members"]:
            self.assertEqual(len(result["prices"][code]), 503)
            self.assertEqual(len(result["dollars"][code]), 503)
            self.assertEqual(Decimal(result["dollars"][code][0]),
                             Decimal("1000000000000000.01000000000000100000000000000001"))
            self.assertEqual(len(result["evidence"][code]["receipts"]), 4)
        self.db.execute("UPDATE stock_bars SET close_price=1 WHERE code=?", [result["members"][0]])
        self.assertEqual(list(pilot._sample(self.db)[0]), result["members"])

    def test_complete_materialized_bars_cannot_mask_source_loss(self):
        code = next(iter(pilot._sample(self.db)[0]))
        self.db.execute("DELETE FROM prices WHERE id IN (SELECT id FROM receipts WHERE code=?)", [code])
        with self.assertRaisesRegex(ValueError, "full price delivery"):
            pilot.build(self.db, self.days)

    def test_incomplete_sample_never_backfills(self):
        code = next(iter(pilot._sample(self.db)[0]))
        self.db.execute("DELETE FROM stock_bars WHERE code=? AND session=?", [code, self.days[-1]])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            pilot.build(self.db, self.days)
        self.db.execute("UPDATE stock_action_review SET action_state='REVIEW_TERMS'")
        with self.assertRaisesRegex(ValueError, "Fewer"):
            pilot.build(self.db, self.days)

    def test_mismatched_lineage_calendar_and_actions(self):
        with self.assertRaisesRegex(ValueError, "calendar"):
            pilot.build(self.db, self.days[1:])
        self.db.execute("UPDATE stock_action_review SET dividends=1 WHERE code='X1'")
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            pilot.build(self.db, self.days)
        self.db.execute("UPDATE receipts SET sha256=repeat('d',64) WHERE id=1")
        with self.assertRaisesRegex(ValueError, "pinned"):
            pilot.build(self.db, self.days)
