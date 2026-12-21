from copy import deepcopy
from pathlib import Path
import sys
import unittest

from quantlab import exposure_report as report


def fixture():
    row = dict(cagr="0", total_return="0", ending_wealth_usd="10000", mean_weight="0.6",
               max_drawdown="0.15", turnover="2", cost_usd="10", ledger_sha256="b"*64,
               years=dict.fromkeys(report.YEARS, "0"))
    strategy = dict(row, cagr="0.01", total_return="0.1", ending_wealth_usd="11000",
                    max_drawdown="0.12", years=dict(row["years"], **{"2018":"0.1"}))
    case = dict(matched_target="0.599", accounts=dict(strategy=strategy, matched=row,
                                                      monthly=dict(row, mean_weight="0.8")))
    case["attribution"] = dict(annual_volatility=dict(strategy="0.16", matched="0.12"),
                               timing_log_gap="0.09531", exposure_log_gap="0",
                               omit_year_gap={y:"0" if y=="2018" else "0.09531" for y in report.YEARS})
    groups = {symbol: {fee: {lag: deepcopy(case) for lag in report.LAGS}
                       for fee in report.FEES} for symbol in report.SYMBOLS}
    return dict(schema=1, plan_sha256="a"*64, research_authorized=False,
                result=dict(policy=dict(research_authorized=False, retrospective=True),
                            warnings=["Check <source>"], groups=groups))


class ExposureReportTests(unittest.TestCase):
    def test_differences_and_ties(self):
        page = report.render(fixture())
        self.assertEqual(page.count("<td>1 / 9</td>"), 48)
        self.assertEqual(page.count("<td>+1.000</td><td>-3.000</td><td>-20.000</td>"), 24)
        self.assertIn("Check &lt;source&gt;", page)
        self.assertIn("59.9000%", page)
        self.assertEqual(page.count("<td>16.00%</td><td>12.00%</td>"), 24)
        self.assertEqual(page.count("<td>+0.0000</td><td>+0.0953</td>"), 24)

    def test_missing_comparison_or_invalid_match(self):
        packet = fixture()
        cases = packet["result"]["groups"]["EFA"]["15"]
        cases["5"]["accounts"]["matched"]["mean_weight"] = "0.600000001"
        with self.assertRaisesRegex(ValueError, "tolerance"):
            report.render(packet)
        cases.pop("5")
        with self.assertRaisesRegex(ValueError, "delay grid"):
            report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(report.render(fixture()))
