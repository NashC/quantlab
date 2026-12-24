from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
import zlib

from quantlab import coverage_gaps as gaps
from quantlab.codec import digest, json_bytes


class GapTests(TestCase):
    def test_cross_listings_do_not_inflate_distinct_additions(self):
        markets = {m:dict(items=[dict(isin=k) for k in ids])
                   for m,ids in (("TO","ABC"), ("AS","ACD"), ("LSE","DE"))}
        self.assertEqual(gaps._overlap(markets), dict(listings=8, distinct_isins=5,
            cross_listed_isins=3, extra_listings=5, extra_distinct_isins=2))

    def test_mismatched_receipt_identity_or_price_blocks_existing_cohort(self):
        item = dict(code="APP", isin="ID", refs=[[1,"eod US APP","digest"]], closes=["5","6","7"])
        source = dict(items=[item], lineage="a", days=["1","2","3"])
        event = dict(symbols=["APP","OTHER"], evidence={"APP":{"isin":"ID"}},
                     days=["2","3"], prices={"APP":["6","7"]}, receipt_lineage="a",
                     receipts={"eod US APP":"digest"})
        self.assertEqual(gaps._match(source,event), ["APP"])
        for change in (dict(receipts={}), dict(evidence={"APP":{"isin":"ID2"}}),
                       dict(prices={"APP":["5","7"]}), dict(days=["1","3"]),
                       dict(receipt_lineage="b")):
            with self.assertRaises(ValueError):
                gaps._match(source,dict(event,**change))

    def test_one_exclusion_for_two_defects_with_multiple_bad_dates(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"panels.sqlite"
            db = sqlite3.connect(path)
            try:
                db.execute("CREATE TABLE panels(key TEXT,payload BLOB,sha TEXT)")
                data = zlib.compress(json_bytes(dict(refs=[[1,"eod TO ABC",""]],
                    holds={"invalid bar":10,"calendar mismatch":1})))
                db.execute("INSERT INTO panels VALUES(?,?,?)",("k",data,digest(b"k"+data)))
                db.commit()
            finally:
                db.close()
            source = dict(TO=dict(items=[],holds={"invalid bar":1,"calendar mismatch":1,"identifier":4}))
            result = gaps._groups(path,source)
            self.assertEqual(result["TO"],{"identifier":4,"calendar mismatch + invalid bar":1})

    def test_panel_replacement_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/(gaps.PANEL+".json")
            path.write_text("{}")
            path.chmod(0o600)
            with self.assertRaises(ValueError):
                gaps.summary(path.parent)
