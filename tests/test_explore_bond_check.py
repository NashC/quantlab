from pathlib import Path
import sys
import unittest

from quantlab import explore_bond_check as study, bond_report, friction_gaps


def fixture():
    row = dict(cagr=".05",max_drawdown=".2",turnover="17",total_return=".4")
    case = dict(cost_usd="300",mean_bil=".25",ledger_sha256="d"*64,
                periods=dict.fromkeys([friction_gaps.FULL,*friction_gaps.WINDOWS],row))
    policy = dict(funds=list(study.FUNDS),fees=list(study.FEES),bands=[0,20],
                  regime="prior_63_sessions_TLT_above_BIL",start=2011,end=2025,
                  bands_sha256="a"*64, research_authorized=False, prospective_approved=False, retrospective=True)
    timing = dict(months=90,wins=45,gap="0")
    item = dict(monthly=case,selective=case,gap=friction_gaps._compare(case,case),
                regimes=dict(leading=timing,lagging=timing),
                years={str(y):dict(growth="0",relief="0") for y in range(2011,2026)})
    full = dict(fees=dict.fromkeys(map(str,study.FEES),item))
    result = dict(full=full, omissions=dict.fromkeys(study.FUNDS,full))
    return dict(plan_sha256="c"*64, research_authorized=False, result=dict(policy=policy,groups=dict(bonds=result)))


class BondReportTests(unittest.TestCase):
    def test_roundoff_does_not_create_window_wins(self):
        packet = fixture()
        years = packet["result"]["groups"]["bonds"]["full"]["fees"]["5"]["years"]
        years["2022"] = dict(growth="1e-47", relief="-1e-47")
        html = bond_report.render(packet)
        self.assertIn("0 of 15 year omissions", html)
        self.assertEqual(bond_report._difference("-1e-47"), 0)
        self.assertGreater(bond_report._difference("1e-12"), 0)

    def test_invalid_market_counts(self):
        packet = fixture()
        packet["result"]["groups"]["bonds"]["full"]["fees"]["5"]["regimes"]["leading"]["wins"] = True
        with self.assertRaisesRegex(ValueError,"regime counts"):
            bond_report.render(packet)

    def test_scope(self):
        packet = fixture()
        self.assertIn("0 of 9", bond_report.render(packet))
        packet["result"]["groups"]["bonds"]["omissions"].pop("AGG")
        with self.assertRaisesRegex(ValueError, "fund omissions"):
            bond_report.render(packet)

    def test_periods(self):
        packet = fixture()
        packet["result"]["groups"]["bonds"]["full"]["fees"]["5"]["years"].pop("2011")
        with self.assertRaisesRegex(ValueError, "year omissions"):
            bond_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(bond_report.render(fixture()))
