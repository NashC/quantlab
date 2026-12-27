import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from quantlab.gold_endpoint_accounts import bind_actions

from quantlab.gold_review_resolution import clears, convention
from quantlab.gold_spike_sources import compare, check_cache


class ResolutionTests(unittest.TestCase):
    def test_split_requires_dated_strict_match(self):
        plan = {"market":"AS"}
        item = dict(id=1,start="2015-01-01",end="2015-04-01",flags=["split review"])
        legs = [dict(nav=1,review=["split review"]),dict(nav=1,review=[])]
        row = dict(plan=plan,flags=[[item],[]],scenarios=dict(endpoint=legs))
        key = ("AS",1,"2015-04-01")
        case = dict(plan=plan,splits=[key],basis=[],spikes=[])
        info = dict(account_route="strict",comparison="aligned",ratio=3)
        splits = {key:("ratio reflected",info)}
        self.assertTrue(clears(row,case,splits))
        self.assertFalse(clears(row,case,{}))
        self.assertFalse(clears(row,dict(case,spikes=[key]),splits))
        for field,value in (("account_route","endpoint"),("ratio",1),("comparison","conflict")):
            self.assertFalse(clears(row,case,{key:("ratio reflected",info | {field:value})}))
        legs[1]["review"]=["split review"]
        self.assertFalse(clears(row,case,splits))
        legs[1]["review"]=[]
        item["start"] = key[2]
        self.assertFalse(clears(row,case,splits))

    def test_dividend_requires_archive_and_bounded_residual(self):
        info = dict(route="archive",archive_days=1,split_count=0,alternative_residual_bp=-1)
        self.assertTrue(convention(info))
        for k,v in (("route","strict"),("archive_days",0),("split_count",1),
                    ("alternative_residual_bp",None),("alternative_residual_bp",1.001)):
            self.assertFalse(convention(info | {k:v}))

    def test_bad_cache_or_quote(self):
        with self.assertRaises(ValueError):
            check_cache({"other.txt":"changed"})
        self.assertEqual(compare([(10,1),(float("nan"),1)],.3),"invalid quote")

    def test_second_source_needs_two_trades(self):
        self.assertEqual(compare([(10,1),(13,1)],.30),"within 10 bp")
        self.assertEqual(compare([(10,1),(13,1)],.31),"basis review")
        for quote in (None,(13,0)):
            self.assertEqual(compare([(10,1),quote],.30),"missing trade")

    def test_us_does_not_shadow_next_market(self):
        with duckdb.connect() as db, TemporaryDirectory() as folder:
            db.execute("create temp table us_events as select 1 id")
            db.sql("select 2 id").write_parquet(str(Path(folder)/"all_actions.parquet"))
            for market, key in [("US",1),("XETRA",2),("US",1)]:
                bind_actions(db, market, Path(folder))
                self.assertEqual(db.sql("select id from a").fetchall(),[(key,)])
