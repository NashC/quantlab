import sys
import unittest
from pathlib import Path

from quantlab import blend_report, blend_sensitivity


def fixture():
    summary = dict(cagr="0.06", max_drawdown=".2", cost_usd="500", turnover="40", ending_wealth_usd="28000")
    accounts = {k:dict.fromkeys(blend_sensitivity.SCENARIOS, summary) for k in blend_report.LABELS}
    policy = dict(downside_sha256="a"*64, horizons=[105,126,147], research_authorized=False,
                  retrospective=True, prospective_approved=False)
    result = dict(policy=policy, accounts=accounts, sensitivity=blend_sensitivity.evaluate(accounts),
                  orders_sha256=dict.fromkeys(accounts, "d"*64))
    return dict(result=result, plan_sha256="b"*64, research_authorized=False)


class BlendReportTests(unittest.TestCase):
    def test_tampered_difference(self):
        packet = fixture()
        self.assertIn("All three", blend_report.render(packet))
        packet["result"]["sensitivity"]["delay"]["cagr"]["vs_equal"] = "1"
        with self.assertRaisesRegex(ValueError, "Changed blend"):
            blend_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(blend_report.render(fixture()))
