from pathlib import Path
import sys
import unittest

from quantlab import missed_report, missed_metrics, history_accounts
from quantlab.general_gaps import FULL


def fixture():
    def case():
        entry = history_accounts.sessions()[0]
        d = "2022-02-01"
        selected = {entry,d}
        scenarios = {d:{entry}}
        paths = {d:dict(cagr=".025",max_drawdown=".09")}
        account = dict(periods={FULL:dict(cagr=".03",max_drawdown=".1")})
        control = dict(monthly=account,baseline=account,omissions=paths)
        stats = missed_metrics.summarize(selected,scenarios,paths,control)
        return dict(checks={d:'b'*64},selected=sorted(selected),scenarios={d:[entry]},control=control,stats=stats,paths=paths)
    p = dict(research_authorized=False,prospective_approved=False,other_decisions_fixed=False,
             retrospective=True,keep_warmup=True,threshold_pct=20,order_cost_bp=5,lags=[0,1,5],
             next_review="monthly",start=2011,end=2025,influence_sha256="b"*64)
    groups = {n:{k:case() for k in ("0","1","5")} for n in ("bonds","global")}
    return dict(research_authorized=False,result=dict(policy=p,groups=groups),plan_sha256="a"*64)


class MissedReportTests(unittest.TestCase):
    def test_corrupt_summary_rejected(self):
        packet = fixture()
        self.assertIn("-0.500",missed_report.render(packet))
        packet["result"]["groups"]["global"]["1"]["stats"]["ahead"] = 1
        with self.assertRaisesRegex(ValueError,"Changed missed"):
            missed_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(missed_report.render(fixture()))
