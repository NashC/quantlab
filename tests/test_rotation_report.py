from unittest import TestCase

from quantlab import rotation_report as report, strategy_walk
from test_strategy_walk import fixture


class RotationComparison(TestCase):
    def test_underwater_duration_includes_entry_cost_and_resets(self):
        rows = [dict(wealth_usd=str(mark), net_return="0") for mark in (9999, 9900, 10000, 9990)]
        risk = report.risk(rows)
        self.assertEqual((risk["longest"], risk["open_sessions"]), (2, 1))

    def test_quarterly_accounts_and_charts(self):
        panel = fixture(strategy_walk.sessions())
        panel["QQQ"] = panel["BIL"]
        spec = dict(schema=1, symbols=["QQQ", "SPY"], equities=["QQQ", "SPY"],
                    lookback=252, frequency="quarterly", top_n=1, equity_cap_pct=70, fee_bp=5)
        policy = dict(schema=3, spec=spec, entry="2017-01-03", through="2025-12-31")
        from quantlab import rotation_rules, rotation_audit
        orders = rotation_rules.build(panel, spec)
        orders["strategy"][policy["entry"]] = orders["monthly"][policy["entry"]]
        with self.assertRaisesRegex(ValueError, "ranks"):
            rotation_audit.schedules(panel, spec, orders, policy["entry"])
        result = report.evaluate(policy, panel, ["<private>"])
        self.assertEqual(len(result["orders"]), 36)
        self.assertEqual(set(result["accounts"]), set(report.LABELS))
        html = report.render(dict(result=result))
        self.assertEqual(html.count("<polyline"), 6)
        self.assertIn("&lt;private&gt;", html)
