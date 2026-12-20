import sys
from pathlib import Path
import unittest

from quantlab import feedback_report, feedback_effects, history_accounts
from quantlab.general_gaps import FULL, WINDOWS


def fixture():
    def case(lag):
        period = dict(cagr=".03", max_drawdown=".1", total_return=".12", turnover="2")
        a = dict(ledger_sha256="a"*64, cost_usd="100", mean_bil=".2",
                 periods={k:period.copy() for k in (FULL,*WINDOWS)})
        chosen = fixed if not lag else fixed | {"2011-01-03"}
        revised = dict(a, ledger_sha256="b"*64) if lag else a
        effects = feedback_effects.compare(fixed, chosen, a, revised, a)
        return dict(decisions=sorted(chosen), account=revised, fixed=a, monthly=a, effects=effects)
    fixed = {history_accounts.sessions()[0]}
    groups = {name:dict(frozen=sorted(fixed), cases={str(l):case(l) for l in (0,1,5)})
              for name in ("global","bonds")}
    policy = dict(research_authorized=False, retrospective=True, prospective_approved=False,
                  threshold_pct=20, order_cost_bp=5, decision_basis="previous_close", lags=[0,1,5],
                  start=2011,end=2025,delay_sha256="a"*64)
    return dict(plan_sha256="b"*64,research_authorized=False,result=dict(policy=policy, groups=groups))


class FeedbackTests(unittest.TestCase):
    def test_roundoff_is_not_an_economic_win(self):
        from copy import deepcopy
        a = fixture()["result"]["groups"]["global"]["cases"]["0"]["account"]
        b = deepcopy(a)
        for w in WINDOWS:
            b["periods"][w]["cagr"] = ".03" + "0"*46 + "1"
        gap = feedback_report.gap(dict(growth_pp="1e-47",loss_pp="-1e-47",cost_usd="-5.18"), a,b)
        self.assertEqual(gap, ("0.000","0.000","-5.18","0 / 5 / 0"))

    def test_changed_schedule_cannot_reuse_ledger(self):
        packet = fixture()
        case = packet["result"]["groups"]["global"]["cases"]["1"]
        case["account"] = case["fixed"]
        with self.assertRaisesRegex(ValueError,"Inconsistent P48"):
            feedback_report.render(packet)

    def test_corrupt_decision_and_comparison(self):
        packet = fixture()
        self.assertIn("Recalculated accounts",feedback_report.render(packet))
        cases = packet["result"]["groups"]["bonds"]["cases"]
        cases["5"]["effects"]["added"] = []
        with self.assertRaisesRegex(ValueError, "Changed P48"):
            feedback_report.render(packet)
        cases["0"]["decisions"].append("2011-01-03")
        with self.assertRaisesRegex(ValueError, "Inconsistent P48"):
            feedback_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(feedback_report.render(fixture()))
