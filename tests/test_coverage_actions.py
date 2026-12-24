import sqlite3
from unittest import TestCase
import zlib

from quantlab.coverage_actions import _diagnose, _rows
from quantlab.codec import digest


class ActionTests(TestCase):
    def setUp(self):
        self.days = ["2024-12-31","2025-01-02","2025-01-03"]
        self.bars = [dict(date=d,close=c,adjusted_close=50) for d,c in zip(self.days,[100,98,49])]
        self.cash = [dict(date=d,currency="CAD",unadjustedValue=2,value=1) for d in self.days[:2]]
        self.splits = [dict(date=self.days[2],split="2/1")]

    def check(self):
        return _diagnose(self.days,"CAD",self.bars,self.cash,self.splits,3)

    def test_ignore_first_close_and_use_raw_cash(self):
        self.assertEqual(self.check(),dict(anchor=True,dividends=1,splits=1,failures={}))

    def test_differentiate_unexplained_return_and_event(self):
        self.cash.pop()
        self.bars[-1]["close"]=47
        result = _diagnose(self.days,"CAD",self.bars,self.cash,self.splits,2)
        self.assertEqual(result["failures"],{"event":1,"other":1})

    def test_reject_currency_and_overlap(self):
        self.cash[-1]["currency"]="USD"
        with self.assertRaises(ValueError):
            self.check()
        self.cash[-1]["currency"]="CAD"
        self.splits[0]["date"]=self.days[1]
        with self.assertRaises(ValueError):
            self.check()

    def test_reject_nonfinite_prices(self):
        self.bars[-1]["close"]="Infinity"
        with self.assertRaises(ValueError):
            self.check()

    def test_original_bytes_must_match(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE responses(job TEXT,sha256 TEXT,original_zlib BLOB)")
        refs = [(i,k+" TO ABC",digest(b"[]")) for i,k in enumerate(("eod","div","splits"),1)]
        for _,job,sha in refs:
            db.execute("INSERT INTO responses VALUES(?,?,?)",(job,sha,zlib.compress(b"[]")))
        segment = dict(days=self.days,checkpoint=3)
        self.assertEqual(_rows(db,refs,"TO",segment),("ABC",[[],[],[]]))
        db.execute("UPDATE responses SET original_zlib=? WHERE rowid=3",(zlib.compress(b"[1]"),))
        with self.assertRaises(ValueError):
            _rows(db,refs,"TO",segment)
