from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import duckdb

from quantlab import gold_reviewed
from quantlab.gold_gap_review import gap_type


class ReviewTest(unittest.TestCase):
    def test_classification(self):
        self.assertEqual(gap_type("absent",5,10,12,None),"isolated gap")
        self.assertEqual(gap_type("absent",0,10,12,None),"no panel trades")
        self.assertEqual(gap_type("absent",5,None,12,None),"extended gap")
        self.assertEqual(gap_type("zero volume",5,10,12,10),"unchanged quote")
        self.assertEqual(gap_type("zero volume",5,10,12,11),"changed without volume")
        self.assertEqual(gap_type("zero volume",5,10,None,11),"thin or suspended")

    def test_pinned_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with self.assertRaises(ValueError):
                gold_reviewed.snapshot("unknown",folder)
            (folder/"sensitivity.parquet").write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError,"changed"):
                gold_reviewed.snapshot(gold_reviewed.PARENT,folder)

    def test_exact_identity_and_return(self):
        event = ("AS",1,"ABC","NLTEST","EUR","2018-01-03",2,["https://example.org"])
        with tempfile.TemporaryDirectory() as tmp, duckdb.connect() as db, patch.object(
                gold_reviewed,"EVENTS",(event,)):
            db.execute("""create table gold as select 1 id,'AS' market,'ABC' code,'NLTEST' isin,
                       'EUR' currency,'Common Stock' asset_class;
                       create table tape as select 1 id,0 i,100 px""")
            db.sql("""select 'AS' market,1 id,1 i,date '2018-01-03' ex_date,2 amount,
                     99 px,100 prior_px,0.01::double ret""").write_parquet(str(Path(tmp)/"sensitivity.parquet"))
            def load():
                return gold_reviewed.reviewed(db,Path(tmp),"AS",["2018-01-02","2018-01-03"])
            self.assertEqual(load()[0],{(1,1):.01})
            for change in ["insert into gold select 1,'AS','ABC','OTHER','EUR','Common Stock'",
                           "update gold set isin='other'","update gold set currency='USD'",
                           "update tape set px=98","insert into tape values (1,1,99)"]:
                db.execute("begin")
                db.execute(change)
                with self.assertRaises(ValueError):
                    load()
                db.execute("rollback")
