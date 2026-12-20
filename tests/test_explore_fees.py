from pathlib import Path
import sys
import unittest

from quantlab import explore_fees as study, fee_report, friction_gaps


def fixture():
    row = dict(cagr=".05",max_drawdown=".2",turnover="17",total_return=".4")
    case = dict(cost_usd="0",mean_bil=".25",ledger_sha256="d"*64,
                periods=dict.fromkeys([friction_gaps.FULL,*friction_gaps.WINDOWS],row))
    policy = dict(names=list(study.NAMES),fees=list(study.FEES),passive="quarterly",
                  cost_basis="assumed_bp_per_dollar_traded",start=2011,end=2025,
                  bond_check_sha256="a"*64, research_authorized=False, prospective_approved=False, retrospective=True)
    trade = dict(tickets=0,max_ticket="0",traded="0",by_symbol=dict.fromkeys(["BIL",*study.explore_bond_check.FUNDS],"0"))
    accounts = {n:{str(f):dict(case) for f in study.FEES} for n in study.NAMES}
    trades = {n:{str(f):dict(trade) for f in study.FEES} for n in study.NAMES}
    result = dict(accounts=accounts,trades=trades,comparisons=study.decompose(accounts))
    return dict(plan_sha256="c"*64, research_authorized=False, result=dict(policy=policy,groups=dict(bonds=result)))


class FeeReportTests(unittest.TestCase):
    def test_independent_attribution(self):
        from quantlab import fee_audit
        group = fixture()["result"]["groups"]["bonds"]
        fee_audit.gaps(group["accounts"], group["comparisons"])
        group["comparisons"]["5"]["monthly"]["growth_wins"] = 1
        with self.assertRaisesRegex(ValueError,"attribution"):
            fee_audit.gaps(group["accounts"], group["comparisons"])

    def test_ticket_count(self):
        packet = fixture()
        packet["result"]["groups"]["bonds"]["trades"]["agg"]["1"]["tickets"] = 2
        with self.assertRaisesRegex(ValueError,"trade totals"):
            fee_report.render(packet)

    def test_totals(self):
        packet = fixture()
        self.assertIn("AGG 80%",fee_report.render(packet))
        packet["result"]["groups"]["bonds"]["trades"]["agg"]["1"]["traded"] = "10"
        with self.assertRaisesRegex(ValueError,"trade totals"):
            fee_report.render(packet)

    def test_decomposition(self):
        accounts = fixture()["result"]["groups"]["bonds"]["accounts"]
        for name, fee, value in [("monthly","0",".06"),("monthly","5",".03"),("selective","5",".04")]:
            a = accounts[name][fee]
            a["periods"] = dict(a["periods"])
            a["periods"][friction_gaps.FULL] = dict(a["periods"][friction_gaps.FULL],cagr=value)
        gap = study.decompose(accounts)["5"]["monthly"]
        self.assertEqual((gap["gross"],gap["cost_effect"],gap["growth"]),("-0.01","0.02","0.01"))


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(fee_report.render(fixture()))
