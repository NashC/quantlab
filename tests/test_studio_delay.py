from decimal import Decimal as D
from unittest import TestCase

from quantlab import rotation_dates, rotation_report, studio_delay as delay


class DelayTests(TestCase):
    def test_invalid_lag_and_off_calendar_orders(self):
        for lag in (True, -1, 3, 1.5):
            with self.assertRaises(ValueError):
                delay._shift(list("abc"), {"a":1},lag)
        with self.assertRaises(ValueError):
            delay._shift(list("abc"), {"a":1,"x":2},1)

    def test_expired(self):
        self.assertEqual(delay._shift(list("abcd"), {"a":1,"b":2,"d":3},1), {"b":1,"c":2})

    def test_idle_entry_and_net_costs(self):
        spec = dict(schema=1, symbols=["GLD","SPY"], equities=["SPY"], frequency="quarterly",
                    lookback=252, top_n=2, equity_cap_pct=100, fee_bp=10,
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
        data = delay.analyze(panel,spec,result)
        self.assertEqual(len(data["cases"]),9)
        for c in data["cases"]:
            self.assertEqual(c["first"],result["days"][c["lag"]])
            self.assertAlmostEqual(float(c["ending_usd"]),(10000 if c["lag"] else 20000)/1.001)
            self.assertAlmostEqual(float(c["fees_usd"]),10/1.001)
        self.assertIn("zero-yield cash",delay.render(data))
        result["accounts"]["benchmark"]["wealth"][-1]="0"
        with self.assertRaisesRegex(ValueError,"baseline"):
            delay.analyze(panel,spec,result)
