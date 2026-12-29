import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

import duckdb

from quantlab import canonical_increment as inc
from quantlab import world_database


class IncrementTests(TestCase):
    def setUp(self):
        self.db=duckdb.connect()
        self.addCleanup(self.db.close)
        world_database.initialize(self.db,"2026-12-13")
        self.db.execute("""CREATE TABLE registry AS SELECT 'US' market,'X' code,'x' listing_id,
                  NULL::BIGINT eod_id,'USD' currency,'ETF' asset_class""")
        self.db.execute("""INSERT INTO receipts VALUES
            (1,'eod US X','eod','US','X','a',1,'ok','','',''),
            (2,'div US X','div','US','X','b',0,'ok','','','')""")

    def test_incomplete(self):
        self.assertEqual(inc.feeds(self.db,0),(1,0))

    def test_complete_late(self):
        self.db.execute("INSERT INTO receipts VALUES (3,'splits US X','splits','US','X','c',0,'ok','','','')")
        self.assertEqual(inc.feeds(self.db,2),(1,1))
        inc.actions(self.db)
        self.assertEqual(self.db.execute("SELECT id FROM additions").fetchall(),[(1,)])

    def test_immutable(self):
        self.db.execute("UPDATE registry SET eod_id=1")
        with self.assertRaises(ValueError):
            inc.feeds(self.db,0)

    def test_failure_preserves_head(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(inc,"run",side_effect=ValueError):
            path=Path(tmp).resolve()
            (path/"chain.json").write_text("[]")
            with self.assertRaises(ValueError):
                inc.advance(path,path,1)
            self.assertEqual(json.loads((path/"chain.json").read_bytes()),[])
