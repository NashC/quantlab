import sys
from pathlib import Path
import unittest

from quantlab import influence_report
from quantlab.general_gaps import FULL, WINDOWS


def fixture():
    period = dict(cagr=".03", max_drawdown=".1", total_return=".12", turnover="2")
    a = dict(ledger_sha256="a"*64, cost_usd="100", mean_bil=".2",
             periods={k:period.copy() for k in (FULL,*WINDOWS)})
    omissions = {"2024-09-03":dict(cagr=".032",max_drawdown=".1"),
                 "2024-11-01":dict(cagr=".029",max_drawdown=".2")}
    groups = {n:{k:dict(baseline=a,monthly=a,omissions=omissions,episodes=[])
                 for k in ("0","1","5")} for n in ("bonds","global")}
    groups["bonds"]["1"]["episodes"].append(dict(start="2024-09-03",end="2024-10-01",account=a,
        attribution=dict(gross_log_bp="1",cost_log_bp="-1",net_log_bp="0")))
    p = dict(research_authorized=False,prospective_approved=False,retrospective=True,
             threshold_pct=20,order_cost_bp=5,other_decisions_fixed=True,keep_warmup=True,
             start=2011,end=2025,lags=[0,1,5],feedback_sha256="a"*64)
    return dict(research_authorized=False,plan_sha256="b"*64,result=dict(policy=p,groups=groups))


class InfluenceTests(unittest.TestCase):
    def test_extreme_dates_and_attribution(self):
        packet = fixture()
        case = packet["result"]["groups"]["bonds"]["1"]
        self.assertEqual(influence_report.summary(case)[1:],
                         ("1 / 2","-0.100","2024-11-01","+0.200","2024-09-03"))
        case["episodes"][0]["attribution"]["net_log_bp"] = "5"
        with self.assertRaisesRegex(ValueError,"Unbalanced"):
            influence_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(influence_report.render(fixture()))
