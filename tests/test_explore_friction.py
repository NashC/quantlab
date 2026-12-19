from pathlib import Path
import sys
import unittest

from quantlab import explore_friction as study, friction_report, friction_gaps


def fixture():
    row = dict(cagr=".05",max_drawdown=".2",turnover="17",total_return=".4")
    case = dict(cost_usd="300",mean_bil=".25",ledger_sha256="d"*64,
                periods=dict.fromkeys([friction_gaps.FULL,*friction_gaps.WINDOWS],row))
    accounts = dict.fromkeys(study.NAMES,dict.fromkeys(friction_gaps.CASES,case))
    screens = {k:dict(state="BLOCKED", blockers={"US:RSP":["<invalid>"]}, warnings={})
               for k in ("styles","bonds")}
    policy = dict(names=list(study.NAMES),fees=list(study.FEES),modes=list(study.MODES),start=2011,end=2025,
                  screens=screens, groups=["original"], matched_sha256="a"*64, research_authorized=False,
                  prospective_approved=False, retrospective=True)
    result = dict(accounts=accounts, gaps=friction_gaps.evaluate(accounts), advantages=study.advantages(accounts))
    return dict(plan_sha256="c"*64, research_authorized=False, result=dict(policy=policy,groups={"original":result}))


class FrictionStudyTests(unittest.TestCase):
    def test_mislabeled_costs_and_exposure(self):
        packet = fixture()
        packet["result"]["policy"]["fees"] = [5, 15, 50]
        with self.assertRaisesRegex(ValueError, "assumptions"):
            friction_report.render(packet)
        packet = fixture()
        packet["result"]["groups"]["original"]["accounts"]["mix"]["monthly5"]["mean_bil"] = "1.01"
        with self.assertRaisesRegex(ValueError, "exposure"):
            friction_report.render(packet)

    def test_independent_comparisons(self):
        from quantlab import friction_audit
        group = fixture()["result"]["groups"]["original"]
        friction_audit.comparisons(group)
        group["gaps"]["bills"]["15"]["loss_wins"] = 1
        with self.assertRaisesRegex(ValueError, "frequency"):
            friction_audit.comparisons(group)

    def test_advantage(self):
        packet = fixture()
        group = packet["result"]["groups"]["original"]
        self.assertIn("&lt;invalid&gt;", friction_report.render(packet))
        group["advantages"]["monthly5"]["fixed"]["relief"] = ".1"
        with self.assertRaisesRegex(ValueError, "comparison"):
            friction_report.render(packet)

    def test_incomplete(self):
        packet = fixture()
        accounts = packet["result"]["groups"]["original"]["accounts"]
        del accounts["fixed"]["quarterly15"]
        with self.assertRaisesRegex(ValueError,"grid"):
            study.advantages(accounts)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(friction_report.render(fixture()))
