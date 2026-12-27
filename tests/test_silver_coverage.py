import unittest

from quantlab.gold_lab import validate
from quantlab.silver_blockers import inspect


class CoverageChecks(unittest.TestCase):
    def test_passive_basket_is_required_and_distinct(self):
        p=dict(market="TO",asset="ETF",currency="CAD",start=2015,end=2016,frequency="monthly",
               bp=5,rule="equal",control="passive",count=3,unique=True,members=False,
               estimate=False,symbols="ABC",tier="silver")
        meta={"markets":{"TO":{"choices":[["ETF","CAD"]]}}}
        validate(dict(p,benchmark_symbols="XYZ DEF"),meta)
        for invalid in (p,dict(p,benchmark_symbols=""),dict(p,benchmark_symbols="XYZ xyz"),
                        dict(p,benchmark_symbols="ABC",control="volatility_63")):
            with self.assertRaises(ValueError):
                validate(invalid,meta)

    def test_inspect_preserves_both_boundaries_and_ended_gaps(self):
        reasons=inspect({1:[(5,"ABC",1)]},[(1,5)],{"last":{"5":4}},{5:set()},
                        {(5,1),(5,2),(5,5)},{(5,3):"no volume"},1)
        self.assertEqual(set(reasons),{("entry",1,5),("no volume",3,5),("absent",4,5),("ended",5,5)})
        reasons=inspect({1:[(5,"ABC",1)]},[(1,2)],{"last":{"5":2}},{5:{1}},{(5,2)}, {},1)
        self.assertEqual(reasons,[("boundary",2,5)])

    def test_duplicate_fill_and_unknown_benchmark_are_rejected(self):
        import duckdb
        from quantlab.gold_lab import targets, BasketUnavailable
        p=dict(market="TO",asset="ETF",currency="CAD",members=False,unique=True,
               rule="equal",control="passive",symbols="ABC",benchmark_symbols="XYZ")
        with duckdb.connect() as db:
            db.sql("""create table gold as select 'TO' market,'ETF' asset_class,'CAD' currency,
                '' cash_flag,false us_member,1 isin_lines,1 k,3 id,'ABC' code from range(2)""")
            for ticker in ("XYZ","ABC"):
                with self.assertRaisesRegex(BasketUnavailable,"Fixed benchmark unavailable"):
                    targets(db,dict(p,benchmark_symbols=ticker),["a","b"],[1])
