import sys
import unittest
from pathlib import Path

from quantlab import blend_report, blend_sensitivity


def fixture():
    summary = dict(cagr="0.06", max_drawdown=".2", cost_usd="500", turnover="40", ending_wealth_usd="28000")
    accounts = {k:dict.fromkeys(blend_sensitivity.SCENARIOS, summary) for k in blend_report.LABELS}
    policy = dict(execution={"monthly":[5,0],"cost15":[15,0],"delay":[5,1]}, downside_sha256="a"*64, horizons=[105,126,147], research_authorized=False,
                  retrospective=True, prospective_approved=False)
    result = dict(policy=policy, accounts=accounts, sensitivity=blend_sensitivity.evaluate(accounts),
                  orders_sha256=dict.fromkeys(accounts, "d"*64))
    return dict(result=result, plan_sha256="b"*64, research_authorized=False)


class BlendReportTests(unittest.TestCase):
    def test_independent_fee_and_delay(self):
        import numpy as np
        from quantlab.blend_audit import account
        levels = np.array([[1.,1.],[1.,1.],[2.,1.]])
        targets = {0:np.array([1.,0.]),1:np.array([0.,1.])}
        for lag in (0,1):
            a = account(levels, targets, .01, lag, 365)
            entry = 10000/1.01
            final = entry*(1+lag)*.99/1.01
            self.assertAlmostEqual(a["ending_wealth_usd"],final)
            self.assertAlmostEqual(a["cost_usd"],10000-entry+entry*(1+lag)-final)

    def test_tampered_difference(self):
        packet = fixture()
        self.assertIn("All three", blend_report.render(packet))
        packet["result"]["sensitivity"]["delay"]["cagr"]["vs_equal"] = "1"
        with self.assertRaisesRegex(ValueError, "Changed blend"):
            blend_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(blend_report.render(fixture()))
