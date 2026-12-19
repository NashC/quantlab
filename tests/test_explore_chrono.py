from pathlib import Path
import sys
import unittest

from quantlab import chrono_report as report


def fixture():
    scores = dict.fromkeys(report.CANDIDATES,".2")
    choices = [dict(year=y,start=f"{y-3}-01-02",through=f"{y-1}-12-31",winner="relative_105",scores=scores)
               for y in range(2011,2026)]
    row = dict(cagr=".05",max_drawdown=".2",turnover="17",total_return="1")
    account = dict(periods=dict.fromkeys(["2011–2025",*report.WINDOWS],row))
    case = dict(accounts=dict.fromkeys(report.LABELS,account),choices=choices)
    policy = dict(research_authorized=False,prospective_approved=False,retrospective=True,blend_sha256="a"*64)
    return dict(plan_sha256="b"*64,research_authorized=False,
                result=dict(policy=policy,cases=dict.fromkeys(["monthly","cost15","delay"],case)))


class ReportTests(unittest.TestCase):
    def test_wrong_winner(self):
        packet = fixture()
        packet["result"]["cases"]["monthly"]["choices"][0]["winner"] = "relative_147"
        with self.assertRaisesRegex(ValueError,"decision"):
            report.render(packet)

    def test_future(self):
        packet = fixture()
        self.assertIn("Annual switch", report.render(packet))
        packet["result"]["cases"]["delay"]["choices"][0]["through"] = "2011-01-01"
        with self.assertRaisesRegex(ValueError,"decision"):
            report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(report.render(fixture()))
