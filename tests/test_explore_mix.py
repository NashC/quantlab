from pathlib import Path
import sys
import unittest

from quantlab import explore_mix as study, mix_report, general_gaps


def fixture():
    row = dict(cagr=".05",max_drawdown=".2",turnover="17")
    case = dict(cost_usd="300",mean_bil=".25",periods=dict.fromkeys([general_gaps.FULL,*general_gaps.WINDOWS],row))
    accounts = dict.fromkeys(mix_report.NAMES,dict.fromkeys(study.CASES,case))
    policy = dict(components=list(study.COMPONENTS),overlays_sha256="a"*64,research_authorized=False,
                  prospective_approved=False,retrospective=True)
    data = dict(correlation=dict.fromkeys(study.COMPONENTS,dict.fromkeys(study.COMPONENTS,"1")),
                volatility=dict.fromkeys(accounts,".1"),risk_shares=dict.fromkeys(study.COMPONENTS,".25"),ratio="1")
    return dict(plan_sha256="b"*64,research_authorized=False,result=dict(policy=policy,accounts=accounts,
                sensitivity=study.sensitivity(accounts),diversification=data,orders_sha256=dict.fromkeys(accounts,"d"*64)))


class PortfolioTests(unittest.TestCase):
    def test_ties_and_tampering(self):
        packet = fixture()
        self.assertIn("Four-way mix",mix_report.render(packet))
        gap = packet["result"]["sensitivity"]["monthly"]["equal"]
        self.assertEqual(gap["growth_wins"],0)
        gap["growth_wins"] = 1
        with self.assertRaisesRegex(ValueError,"comparison"):
            mix_report.render(packet)

    def test_duplicate_bill_must_match(self):
        inputs = {k:dict(panel={**dict.fromkeys(range(i*9,i*9+9)), "BIL":[1]}) for i,k in enumerate(study.GROUPS)}
        self.assertEqual(len(study.join(inputs)),19)
        inputs["countries"]["panel"]["BIL"] = [2]
        with self.assertRaisesRegex(ValueError,"different BIL"):
            study.join(inputs)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(mix_report.render(fixture()))
