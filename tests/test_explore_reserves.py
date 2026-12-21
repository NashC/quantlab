from pathlib import Path
import sys
import unittest

from quantlab import lag_periods, reserve_report, fixed_grid
from quantlab.general_gaps import FULL, WINDOWS


def fixture():
    def account(rate):
        return dict(ledger_sha256="a"*64, mean_bil=".2", cost_usd="132.09",
                    periods={w:dict(cagr=rate, max_drawdown=".15", turnover="2", total_return=".12")
                             for w in (FULL,*WINDOWS)})

    def case():
        base = account(".04")
        rows = {}
        for k in ("scaled", "risk", *fixed_grid.RESERVES):
            a = base if k == "scaled" else account(".042")
            rows[k] = dict(account=a, realized=dict.fromkeys((FULL,*WINDOWS), ".05"),
                           gap=lag_periods.compare(base,a))
        return rows

    p = dict(research_authorized=False, prospective_approved=False, retrospective=True,
             annual_sessions=252,fixed_pct=[20,30,40,50,60],benchmark="BIL",order_cost_bp=5,
             lags=[0,1,5],start=2011,end=2025,match_sha256="b"*64)
    groups = {n:{k:case() for k in ("0","1","5")} for n in ("bonds","global")}
    return dict(research_authorized=False,result=dict(policy=p,groups=groups),plan_sha256="a"*64)


class ReserveReportTests(unittest.TestCase):
    def test_inconsistent_positive_risk(self):
        packet = fixture()
        packet["result"]["groups"]["bonds"]["0"]["50"]["realized"][WINDOWS[0]] = ".051"
        with self.assertRaisesRegex(ValueError, "Inconsistent realized"):
            reserve_report.render(packet)

    def test_corrupt_results_rejected(self):
        packet = fixture()
        self.assertIn("+0.200",reserve_report.render(packet))
        case = packet["result"]["groups"]["global"]["1"]
        case["30"]["gap"]["wins"] = 0
        with self.assertRaisesRegex(ValueError,"Changed reserve"):
            reserve_report.render(packet)
        case["20"]["realized"][FULL] = "-1"
        with self.assertRaisesRegex(ValueError,"Invalid realized"):
            reserve_report.render(packet)
        del case["60"]
        with self.assertRaisesRegex(ValueError,"Incomplete reserve"):
            reserve_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(reserve_report.render(fixture()))
