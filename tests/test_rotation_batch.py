from copy import deepcopy
from decimal import Decimal as D
from unittest import TestCase

from quantlab import rotation_batch as batch, rotation_dates, rotation_report
from test_strategy_walk import fixture


class RotationBatchTests(TestCase):
    @classmethod
    def setUpClass(cls):
        spec = dict(schema=1, symbols=["QQQ", "SPY"], equities=["QQQ", "SPY"], fee_bp=5,
                    top_n=1, frequency="quarterly", lookback=126, equity_cap_pct=70,
                    start_year=2017, end_year=2017)
        days = rotation_dates.sessions(spec)
        panel = fixture(days)
        panel["QQQ"] = panel["BIL"]
        policy = dict(schema=3, controls=["equal_hold", "equal_reset"], bundle_sha256="a"*64,
                      entry=rotation_dates.entry(spec), through=days[-1], starting_cash_usd="10000",
                      retrospective=True, research_authorized=False)
        grid = batch.expand(spec)
        cls.cases = [rotation_report.evaluate(dict(policy, spec=s), panel, ["<private>"]) for s in grid]
        cls.frozen = dict(policy, schema=4, spec=spec, variants=grid)

    def test_full_year_grid_and_report(self):
        sensitivity = batch.summarize(self.cases)
        self.assertEqual([(r["lookback"], r["frequency"]) for r in sensitivity],
                         [(n, f) for n in (63,126,252) for f in ("monthly", "quarterly")])
        a = self.cases[0]["accounts"]
        for k in batch.CONTROLS:
            observed = D(sensitivity[0][k]["total_return"])
            self.assertAlmostEqual(observed, (D(a["strategy"]["wealth"][-1])-D(a[k]["wealth"][-1]))/10000)
        packet = dict(schema=1, plan_sha256="b"*64, research_authorized=False,
                      result=dict(cases=self.cases, sensitivity=sensitivity, policy=self.frozen))
        page = batch.render(packet)
        self.assertEqual(page.count("<tr>"), 20)
        self.assertIn("&lt;private&gt;", page)
        sensitivity[0]["monthly"]["cagr"] = "50"
        with self.assertRaises(ValueError):
            batch.render(packet)

    def test_reject_mismatches(self):
        for mutate in (lambda c:c.pop(), lambda c:c.__setitem__(1, c[0]),
                       lambda c:c[2]["policy"].update(bundle_sha256="b"*64),
                       lambda c:c[2]["policy"]["spec"].update(fee_bp=10),
                       lambda c:c[2]["days"].pop(),
                       lambda c:c[2]["accounts"]["strategy"]["summary"]["years"].update({"2017":"0.2"}),
                       lambda c:c[2]["accounts"]["strategy"]["risk"].update(open_sessions=-1),
                       lambda c:c[2]["accounts"]["strategy"]["summary"].update(cost_usd="-1"),
                       lambda c:c[2]["accounts"]["strategy"]["summary"].update(ending_wealth_usd="1"),
                       lambda c:c[2]["accounts"]["monthly"]["summary"].update(ledger_sha256="f"*64),
                       lambda c:c[2]["accounts"]["strategy"]["summary"].update(max_drawdown="2")):
            modified = deepcopy(self.cases)
            mutate(modified)
            with self.assertRaises(ValueError):
                batch.summarize(modified)
