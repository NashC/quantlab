from decimal import Decimal as D
from unittest import TestCase

from quantlab import rotation_dates, rotation_report, studio_benchmark


class BenchmarkTests(TestCase):
    def test_matched_weights_and_saved_cap(self):
        spec = dict(schema=1, symbols=["GLD","SPY"], equities=["SPY"], frequency="quarterly",
                    lookback=252, top_n=2, equity_cap_pct=60, fee_bp=7,
                    start_year=2020, end_year=2020)
        dates = rotation_dates.sessions(spec)
        start = rotation_dates.entry(spec)
        panel = {}
        for s in ("GLD","SPY","BIL"):
            rows = panel[s] = []
            prev = 100
            for day in dates:
                price = 200 if day > start and s != "BIL" else 100
                rows.append(dict(date=day, close=str(price), total_index=str(D(price)/100),
                                 cash="0" if rows else None, split="1" if rows else None,
                                 total_return=str(D(price)/prev-1) if rows else None))
                prev = price
        result = rotation_report.evaluate(dict(spec=spec,entry=start,through=dates[-1]),panel,[])
        w = dict(GLD=5000,SPY=5000,BIL=0)
        report = studio_benchmark.compare(panel,result,w)
        self.assertEqual(report["custom"],report["strategy"])
        self.assertEqual(report["resets"],4)
        self.assertIn("SPY 50.00%",studio_benchmark.render(report))
        for bad in [dict(w,BIL=True),dict(w,GLD=4000),dict(w,GLD=0,SPY=10000),dict(w,OTHER=0)]:
            with self.assertRaises(ValueError):
                studio_benchmark.compare(panel,result,bad)
