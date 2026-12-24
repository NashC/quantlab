from decimal import Decimal
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import zlib

from quantlab import market_eligibility as market
from quantlab.codec import digest, json_bytes


class MarketEligibilityTests(TestCase):
    def setUp(self):
        days = ["2023-12-29","2024-01-02"]
        self.row = dict(code="ABNB", isin="US0090661010", population="active", actions=0,
                        holds={}, closes=["1","2"], refs=[[i,f"{k} US ABNB","a"*64]
                        for i,k in enumerate(("eod","div","splits"), 1)])
        self.segment = dict(days=days,items=[self.row],currency="USD",holds={},
                            checkpoint=market.pilot_projection.COUNT,lineage="source")
        self.study = dict(days=days,prices=dict(ABNB=[Decimal(1),Decimal(2)]), lineage="source",
                          events=[], receipts={job:sha for _,job,sha in self.row["refs"]})
        cal = patch.object(market,"_sessions",return_value=days)
        cal.start()
        self.addCleanup(cal.stop)

    def test_receipts_and_prices_must_match_the_existing_study(self):
        self.assertEqual(market._screen("US",self.segment,None)["price_only"],1)
        self.assertEqual(market._screen("US",self.segment,self.study)["admitted_symbols"],["ABNB"])
        for change in (dict(lineage="different"),dict(prices=dict(ABNB=[1,3])),
                       dict(receipts={}),dict(events=[dict(security_id="ABNB")])):
            with self.assertRaises(ValueError):
                market._screen("US",self.segment,dict(self.study,**change))

    def test_rejects_currency_calendar_identity_actions_and_missing_prices(self):
        for change in (dict(currency="EUR"),dict(days=[]),dict(items=[self.row,self.row])):
            with self.assertRaises(ValueError):
                market._screen("US",dict(self.segment,**change),None)
        for change in (dict(actions=1),dict(holds={"gap":1}),dict(closes=["0","1"]),
                       dict(refs=[]),dict(isin="US0090661011")):
            with self.assertRaises(ValueError):
                market._screen("US",dict(self.segment,items=[dict(self.row,**change)]),None)

    def test_reasons_overlap_and_mixed_cache_fails(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"cache.sqlite"
            db = sqlite3.connect(path)
            try:
                db.execute("CREATE TABLE panels(key TEXT,payload BLOB,sha TEXT)")
                for code,holds in (("ABNB",{}),("XYZ",{"invalid bar":5,"calendar mismatch":1})):
                    data = zlib.compress(json_bytes(self.row if not holds else dict(refs=[[1,f"eod US {code}",""]],holds=holds)))
                    db.execute("INSERT INTO panels VALUES(?,?,?)",(code,data,digest(code.encode()+data)))
                db.commit()
            finally:
                db.close()
            self.segment["holds"]={"identifier":3,"invalid bar":1,"calendar mismatch":1}
            self.assertEqual(market._exclusions(path,{"US":self.segment}),{"US":4})
            self.row["closes"][1]="3"
            with self.assertRaisesRegex(ValueError,"Price cache"):
                market._exclusions(path,{"US":self.segment})
            self.row["closes"][1]="2"
            self.segment["holds"]={}
            with self.assertRaises(ValueError):
                market._exclusions(path,{"US":self.segment})

    def test_changed_panel_cannot_authorize(self):
        with patch.object(market.explore_inputs,"_read",return_value=b"{}"):
            with self.assertRaises(ValueError):
                market.summary(Path("panel.json"))
