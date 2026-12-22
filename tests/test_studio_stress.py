from decimal import Decimal as D
from unittest import TestCase

from quantlab import rotation_dates, rotation_report, studio_stress as stress


class StressTests(TestCase):
    def test_coverage_and_recovery_beyond_window(self):
        days = list("abcdef")
        values = list(map(D, [200, 100, 120, 90, 110, 120]))
        self.assertIsNone(stress._episode(days, values, "b", "g"))
        part = stress._episode(days, values, "b", "e")
        self.assertEqual(part, dict(change="0.1", drawdown="0.25", peak="c", trough="d", recovery="f"))
        self.assertIsNone(stress._episode(days[:-1], values[:-1], "b", "e")["recovery"])
        self.assertIsNone(stress._episode(days, values, "b", "c")["trough"])
        with self.assertRaisesRegex(ValueError, "boundary"):
            stress._episode(days, values, "bb", "d")

    def test_imported_equity_defaults_do_not_override_known_assets(self):
        names = ["SPY","GLD","TLT","BIL","IEF","SHY"]
        self.assertEqual([stress._shock(s,names,-35,6,5,-10) for s in names],
                         [-35,5,6,0,6,6])

    def test_drift_and_ledger_binding(self):
        spec = dict(schema=1, symbols=["SPY","TLT"], equities=["SPY"], frequency="quarterly",
                    lookback=252, top_n=2, equity_cap_pct=100, fee_bp=0,
                    start_year=2020, end_year=2020)
        days = rotation_dates.sessions(spec)
        panel = {}
        for symbol in ("SPY","TLT","BIL"):
            rows = panel[symbol] = []
            previous = 100
            for i,day in enumerate(days):
                price = 100
                if symbol == "SPY":
                    if day == "2020-03-23":
                        price = 50
                    if day == days[-1]:
                        price = 300
                rows.append(dict(date=day, close=str(price), total_index=str(D(price)/100),
                                 cash="0" if i else None, split="1" if i else None,
                                 total_return=str(D(price)/previous-1) if i else None))
                previous = price
        policy = dict(spec=spec, entry=rotation_dates.entry(spec), through=days[-1])
        result = rotation_report.evaluate(policy, panel, [])
        data = stress.analyze(panel, spec, result)
        self.assertEqual(data["as_of"], days[-1])
        for account in data["accounts"].values():
            self.assertEqual(D(account["weights"]["SPY"]), D(".75"))
            self.assertEqual(D(account["scenarios"]["Equity crash"]), D("-.2475"))
            episode = account["history"]["Pandemic selloff"]
            self.assertEqual(D(episode["drawdown"]), D(".25"))
            self.assertEqual(episode["recovery"], "2020-03-24")
            self.assertIsNone(account["history"]["2022 repricing"])
        page = stress.render(data)
        for token in ("Outside full coverage", "-24.75%", "2020-03-24", "75.00%"):
            self.assertIn(token,page)
        result["accounts"]["benchmark"]["wealth"][-1] = "10000"
        with self.assertRaisesRegex(ValueError,"ledger"):
            stress.analyze(panel,spec,result)
