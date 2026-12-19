import sys
import unittest
from pathlib import Path
from quantlab import overlay_report as report


def fixture():
    row = dict(cagr=".05",max_drawdown=".2",turnover="17",total_return="1")
    screens = {k:dict(state="READY",blockers={},warnings={}) for k in report.GROUPS}
    screens["sectors"].update(state="BLOCKED",blockers={"XLE":["<bad>"]})
    policy = dict(general_sha256="c"*64,screens=screens,research_authorized=False,
                  prospective_approved=False,retrospective=True)
    groups = {}
    for k in ("countries","real_assets"):
        part = dict(assets=dict.fromkeys(report.GROUPS[k].split()+["BIL"],".1"),
                    costs="0",total="1",reset=".2",hold=".8")
        a = dict(periods={"2011–2025":row},attribution=part,
                 regimes=dict.fromkeys(["up","down"],dict(sessions=100,growth_gap=".01")))
        groups[k] = dict.fromkeys(report.LABELS,a)
    return dict(plan_sha256="b"*64,research_authorized=False,result=dict(policy=policy,groups=groups))


class OverlayReportTests(unittest.TestCase):
    def test_wrong_contributions(self):
        packet = fixture()
        packet["result"]["groups"]["countries"]["adaptive"]["attribution"]["assets"]["BIL"] = ".2"
        with self.assertRaises(ValueError):
            report.render(packet)

    def test_blocked(self):
        packet = fixture()
        self.assertIn("&lt;bad&gt;",report.render(packet))
        packet["result"]["groups"]["sectors"] = {}
        with self.assertRaisesRegex(ValueError,"groups"):
            report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(report.render(fixture()))
