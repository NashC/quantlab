from pathlib import Path
import sys
import unittest

from quantlab import explore_mix as study, matched_report, general_gaps


def fixture():
    row = dict(cagr=".05",max_drawdown=".2",turnover="17")
    case = dict(cost_usd="300",mean_bil=".25",periods=dict.fromkeys([general_gaps.FULL,*general_gaps.WINDOWS],row))
    accounts = dict.fromkeys(matched_report.LABELS,dict.fromkeys(study.CASES,case))
    screens = {k:dict(state="BLOCKED", blockers={"US:RSP":["<invalid>"]}, warnings={})
               for k in ("styles","bonds")}
    policy = dict(screens=screens, mix_sha256="a"*64, research_authorized=False,
                  prospective_approved=False, retrospective=True)
    result = dict(accounts=accounts, gaps=study.gaps(accounts), orders_sha256=dict.fromkeys(accounts,"b"*64),
                  risk=dict(fills=216,capped=1,flat=0))
    return dict(plan_sha256="c"*64, research_authorized=False, result=dict(policy=policy,groups={"original":result}))


class MatchedTests(unittest.TestCase):
    def test_impossible_counts(self):
        for key, value in (("fills",215), ("capped",217), ("flat",-1), ("capped",True)):
            packet = fixture()
            packet["result"]["groups"]["original"]["risk"][key] = value
            with self.assertRaisesRegex(ValueError,"risk counts"):
                matched_report.render(packet)

    def test_covariance_and_cancellation(self):
        import numpy as np
        from quantlab.matched_audit import risk_weight
        r = np.arange(63, dtype=float)
        weights = np.array([.4, .2])
        self.assertAlmostEqual(risk_weight(np.array([r,2*r]),weights)[0], .8/1.5)
        self.assertEqual(risk_weight(np.array([r,-r]),weights), (.8,True,True))
        self.assertEqual(risk_weight(np.zeros((2,63)),weights), (0.,False,True))

    def test_scope(self):
        packet = fixture()
        self.assertIn("&lt;invalid&gt;", matched_report.render(packet))
        packet["result"]["policy"]["screens"]["styles"]["state"] = "READY"
        with self.assertRaisesRegex(ValueError,"scope"):
            matched_report.render(packet)

    def test_tampering(self):
        packet = fixture()
        packet["result"]["groups"]["original"]["gaps"]["monthly"]["risk"]["loss_wins"] = 1
        with self.assertRaisesRegex(ValueError,"comparison"):
            matched_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(matched_report.render(fixture()))
