import sys
import unittest
from pathlib import Path
from quantlab import general_report as report, general_gaps


def fixture():
    row = dict(cagr=".05",max_drawdown=".2",turnover="17",total_return="1")
    account = dict(ledger_sha256="1"*64,periods=dict.fromkeys([general_gaps.FULL,*general_gaps.WINDOWS],row))
    accounts = dict.fromkeys(report.LABELS,account)
    screens = {k:dict(state="READY",blockers={},warnings={}) for k in report.GROUPS}
    screens["sectors"].update(state="BLOCKED",blockers={"XLE":["<bad>"]})
    policy = dict(fee_bp=5,bill_weight="0.2",top=4,training_years=3,horizons=[105,126,147],groups=report.GROUPS,screens=screens,research_authorized=False,prospective_approved=False,retrospective=True)
    case = dict(accounts=accounts,gaps=general_gaps.evaluate(accounts))
    return dict(plan_sha256="b"*64,research_authorized=False,
                result=dict(policy=policy,groups=dict.fromkeys(["countries","real_assets"],case)))


class GeneralReportTests(unittest.TestCase):
    def test_independent_counts(self):
        from quantlab.explore_general import _audit_gaps
        case = fixture()["result"]["groups"]["countries"]
        _audit_gaps(case)
        case["gaps"]["adaptive"]["growth_wins"] = 1
        with self.assertRaisesRegex(ValueError,"window counts"):
            _audit_gaps(case)

    def test_cannot_score_blocked(self):
        packet = fixture()
        self.assertIn("&lt;bad&gt;",report.render(packet))
        packet["result"]["groups"]["sectors"] = {}
        with self.assertRaisesRegex(ValueError,"scope"):
            report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(report.render(fixture()))
