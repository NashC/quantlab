from pathlib import Path
import sys
import unittest

from quantlab import lag_periods, semideviation_report
from quantlab.general_gaps import FULL, WINDOWS


def fixture():
    def account(rate):
        return dict(ledger_sha256="a"*64, mean_bil=".2", cost_usd="132.09",
                    periods={w:dict(cagr=rate, max_drawdown=".15", turnover="2", total_return=".12")
                             for w in (FULL,*WINDOWS)})

    def case():
        equal, risk = account(".04"), account(".042")
        day = "2022-02-01"
        losses = dict(total=1, behind=1, deeper=0, worst_wealth_date=day, worst_drawdown_date=day,
                      worst_wealth_pct="1", worst_drawdown_pp="0",
                      details={day:dict(wealth_pct="1",drawdown_pp="0")})
        return dict(equal=equal,risk=risk,gap=lag_periods.compare(equal,risk),losses=losses)

    p = dict(research_authorized=False, prospective_approved=False, retrospective=True,
             lookback=126,bil_pct=20,order_cost_bp=5,lags=[0,1,5],start=2011,end=2025,missed_sha256="b"*64)
    groups = {n:{k:case() for k in ("0","1","5")} for n in ("bonds","global")}
    return dict(research_authorized=False,result=dict(policy=p,groups=groups),plan_sha256="a"*64)


class WeightReportTests(unittest.TestCase):
    def test_corrupt_summary_rejected(self):
        packet = fixture()
        self.assertIn("+0.200",semideviation_report.render(packet))
        case = packet["result"]["groups"]["global"]["1"]
        case["gap"]["wins"] = 0
        with self.assertRaisesRegex(ValueError,"Changed weight"):
            semideviation_report.render(packet)
        case["losses"]["behind"] = 0
        with self.assertRaisesRegex(ValueError,"Changed omission"):
            semideviation_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(semideviation_report.render(fixture()))
