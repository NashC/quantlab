from copy import deepcopy
from pathlib import Path
import sys
import unittest

from quantlab import momentum_report as mr, strategy_walk


def fixture():
    days = strategy_walk.sessions()
    rows = [dict(date=d,wealth_usd="9990" if d < "2018" else "10989",
                 cost_usd="10" if d == "2017-01-03" else "0",turnover="0",
                 sleeves={"SPY":dict(weight="0.8" if d != days[-1] else "0")})
            for d in days if d >= "2017"]
    group = mr.summarize("SPY",{fee:dict.fromkeys(mr.LABELS,rows) for fee in mr.FEES})
    targets = {s:{f["fill_date"]:"0.8" for f in strategy_walk.schedule(days,"momentum")} for s in mr.SYMBOLS}
    return dict(schema=1,plan_sha256="a"*64,research_authorized=False,result=dict(
        groups={s:deepcopy(group) for s in mr.SYMBOLS}, targets=targets,
        policy=dict(research_authorized=False,retrospective=True)))


class MomentumReportTests(unittest.TestCase):
    def test_entry_cost_and_prior_year_close(self):
        packet = fixture()
        row = packet["result"]["groups"]["SPY"]["5"]["strategy"]
        self.assertEqual(row["mean_weight"],"0.8")
        self.assertEqual(row["cost_usd"],"10")
        self.assertEqual(row["max_drawdown"],"0.001")
        self.assertEqual(row["years"]["2018"],"0.1")
        self.assertIn("10.00%",mr.render(packet))
        row["years"]["2018"] = "0.2"
        with self.assertRaisesRegex(ValueError,"reconcile"):
            mr.render(packet)

    def test_invalid_risk_metrics(self):
        packet = fixture()
        row = packet["result"]["groups"]["GLD"]["15"]["monthly"]
        for key, value in (("turnover","-1"), ("cost_usd","NaN"), ("mean_weight","1.1"),
                           ("max_drawdown","-0.2"), ("cagr","Infinity")):
            before = row[key]
            row[key] = value
            with self.assertRaisesRegex(ValueError, "metrics"):
                mr.render(packet)
            row[key] = before

    def test_incomplete_targets(self):
        packet = fixture()
        packet["result"]["targets"]["EFA"].popitem()
        with self.assertRaisesRegex(ValueError,"grid"):
            mr.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(mr.render(fixture()))
