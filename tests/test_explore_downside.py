from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

from quantlab import downside_report, downside_study as study, downside_crises, resilience_study


def fixture():
    names = list(resilience_study.design())
    all_keys = [*study.CONTROLS, *names, *("matched_"+n for n in names)]
    losses = dict.fromkeys(all_keys, ".3")
    episode = dict(peak="2008-01-02", trough="2008-02-01", recovery=None, underwater_sessions=300)
    row = dict(summary=dict(cagr=".06", ending_wealth_usd="30000", max_drawdown=".3"),
               episodes=dict(deepest=episode, longest=episode, open_sessions=300),
               crises=[dict(name=w[0], trough="2008-02-01", recovery=None, total_return="-.2", max_drawdown=".25") for w in downside_crises.WINDOWS])
    sample = dict(median=".3", p95=".6", frequencies={"10":"1", "20":".9", "30":".5", "40":".2"})
    result = dict(samples=dict.fromkeys(all_keys, sample), accounts=dict.fromkeys(all_keys, row),
                  attribution={n: study.bridge(n, losses) for n in names}, retrospective=True,
                  screens={}, resilience_sha256="a"*64, research_authorized=False, prospective_approved=False)
    return dict(result=result, plan_sha256="c"*64, research_authorized=False)


class DownsideTests(unittest.TestCase):
    def test_independent_distribution_rejects_changes(self):
        import numpy as np
        from quantlab.downside_audit import distribution
        marks = np.array([10000., 8000.] + [8000.]*126)
        sample = dict(median=".2", p95=".2", frequencies={"10":"1","20":"1","30":"0","40":"0"})
        distribution(marks, sample)
        with self.assertRaisesRegex(ValueError, "quantile"):
            distribution(marks, dict(sample, p95=".21"))
        sample["frequencies"]["20"] = "0"
        with self.assertRaisesRegex(ValueError, "threshold"):
            distribution(marks, sample)

    def test_attribution(self):
        losses = dict(spy_80=".4", equal=".3", matched_relative_126=".32", relative_126=".17")
        parts = study.bridge("relative_126", losses)
        self.assertEqual([D(parts[k]) for k in ("diversification","allocation","timing","total")],
                         list(map(D, [".1","-.02",".15",".23"])))
        losses.update(trend_105=".5", matched_trend_105=".35")
        parts = study.bridge("trend_105", losses)
        self.assertEqual(D(parts["diversification"]), 0)
        self.assertEqual(D(parts["total"]), D("-.1"))

    def test_report_rejects_invalid_distribution(self):
        packet = fixture()
        self.assertIn("Open", downside_report.render(packet))
        packet["result"]["samples"]["equal"]["frequencies"]["30"] = ".05"
        with self.assertRaisesRegex(ValueError, "loss distribution"):
            downside_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(downside_report.render(fixture()))
