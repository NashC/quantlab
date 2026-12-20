from pathlib import Path
import sys
import unittest

from quantlab import explore_delay, lag_periods, lag_report
from quantlab.quote_plan_report import NAMES


def fixture():
    def account():
        period = dict(cagr=".03", max_drawdown=".1", total_return=".12", turnover="2")
        return dict(ledger_sha256="a"*64, cost_usd="100", mean_bil=".2",
                    periods={k:period.copy() for k in (lag_periods.FULL,*lag_periods.WINDOWS)})
    accounts = {n:{k:account() for k in ("0","1","5")} for n in NAMES}
    zero = lag_periods.compare(account(),account())
    p = dict(research_authorized=False, prospective_approved=False, retrospective=True, order_cost_bp=5,
             lags=[0,1,5], hold_decisions_fixed=True, start=2011, end=2025, quote_plan_sha256="f"*64)
    return dict(plan_sha256="b"*64, research_authorized=False, result=dict(policy=p, accounts=accounts,
                changes={n:dict.fromkeys(("1","5"),zero) for n in NAMES},
                edges={g:dict.fromkeys(("0","1","5"),zero) for g in explore_delay.PAIRS}))


class DelayTests(unittest.TestCase):
    def test_display_rechecks_paired_changes(self):
        packet = fixture()
        self.assertIn("Effect of waiting",lag_report.render(packet))
        packet["result"]["accounts"]["monthly"]["5"]["cost_usd"] = "99"
        with self.assertRaisesRegex(ValueError, "paired result"):
            lag_report.render(packet)

    def test_fixed_decisions_required(self):
        packet = fixture()
        packet["result"]["policy"]["hold_decisions_fixed"] = False
        with self.assertRaises(ValueError):
            lag_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(lag_report.render(fixture()))
