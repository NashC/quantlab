from pathlib import Path
import sys
import unittest

from quantlab import lag_periods, downmatch_report, downmatch_metrics, history_accounts
from quantlab.general_gaps import FULL, WINDOWS


def fixture():
    def account(rate):
        return dict(ledger_sha256="a"*64, mean_bil=".2", cost_usd="132.09",
                    periods={w:dict(cagr=rate, max_drawdown=".15", turnover="2", total_return=".12")
                             for w in (FULL,*WINDOWS)})

    def case():
        equal, risk = account(".04"), account(".042")
        return dict(scaled=equal,risk=risk,gap=lag_periods.compare(equal,risk))

    def basket():
        from decimal import Decimal
        days = history_accounts.sessions()
        stats = {day:(dict(state="warmup", target="0",unit="0") if i <= 126 else
                      dict(state="matched", target=".008", unit=".01"))
                 for i,day in enumerate(days) if not i or day[:7] != days[i-1][:7]}
        summary = downmatch_metrics.summarize({d:{"BIL": Decimal(".2")} for d in stats}, stats)
        return dict(stats=stats, reserves=dict.fromkeys(stats,".2"), summary=summary,
                    cases={k:case() for k in ("0","1","5")})

    p = dict(research_authorized=False, prospective_approved=False, retrospective=True,
             lookback=126,minimum_bil_pct=20,benchmark="BIL",order_cost_bp=5,lags=[0,1,5],start=2011,end=2025,weights_sha256="b"*64)
    groups = {n:basket() for n in ("bonds","global")}
    return dict(research_authorized=False,result=dict(policy=p,groups=groups),plan_sha256="a"*64)


class WeightReportTests(unittest.TestCase):
    def test_corrupt_summary_rejected(self):
        packet = fixture()
        self.assertIn("+0.200",downmatch_report.render(packet))
        case = packet["result"]["groups"]["global"]["cases"]["1"]
        case["gap"]["wins"] = 0
        with self.assertRaisesRegex(ValueError,"Changed weight"):
            downmatch_report.render(packet)
        packet["result"]["groups"]["global"]["summary"]["total"] = 179
        with self.assertRaisesRegex(ValueError,"Changed match"):
            downmatch_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(downmatch_report.render(fixture()))
