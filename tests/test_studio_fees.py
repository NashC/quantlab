from decimal import Decimal as D
from unittest import TestCase

from quantlab import rotation_dates, rotation_report, studio_fees


class FeeTests(TestCase):
    def test_entry_cost_and_drag_after_doubling(self):
        spec = dict(schema=1, symbols=["GLD","SPY"], equities=["SPY"], frequency="quarterly",
                    lookback=252, top_n=2, equity_cap_pct=100, fee_bp=7,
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
        data = studio_fees.analyze(panel,spec,result)
        self.assertEqual([c["fee"] for c in data["cases"]],[0,5,7,10,25])
        for case in data["cases"]:
            for m in case["metrics"].values():
                cost = 10000-10000/(1+case["fee"]/10000)
                self.assertAlmostEqual(float(m["cost_usd"]),cost)
                self.assertAlmostEqual(float(m["drag"]),2*cost)
        self.assertIn("7 (saved)",studio_fees.render(data))
        history = result["accounts"]["benchmark"]["wealth"]
        old = history[1]
        history[1] = "0"
        with self.assertRaisesRegex(ValueError,"baseline"):
            studio_fees.analyze(panel,spec,result)
        history[1] = old
        result["accounts"]["strategy"]["summary"]["cost_usd"]="0"
        with self.assertRaisesRegex(ValueError,"baseline"):
            studio_fees.analyze(panel,spec,result)
