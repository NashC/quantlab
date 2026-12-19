import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from quantlab import explore_tails, tail_report, tail_sampling, tail_severity, resilience_study


def fixture(bad=False):
    design = resilience_study.design()
    names = [*design, *("matched_"+k for k in design), "spy_80","equal","bills_40"]
    draws = dict.fromkeys(names, np.full(2000, .3))
    score = tail_severity.summarize(draws["equal"])
    if bad:
        score["p95"] = ".31"
    original = dict.fromkeys(names, {k:score[k] for k in ("median","p95","frequencies")})
    with patch.object(tail_sampling, "simulate", return_value=draws):
        scenarios = explore_tails.scenarios(draws, original)
    policy = dict(benchmarks=design, research_authorized=False, prospective_approved=False,
                  retrospective=True, downside_sha256="a"*64)
    return dict(result=dict(policy=policy, scenarios=scenarios), plan_sha256="b"*64, research_authorized=False)


class TailTests(unittest.TestCase):
    def test_requires_original_and_pairs(self):
        with self.assertRaisesRegex(ValueError, "sample differs"):
            fixture(True)
        packet = fixture()
        self.assertIn("Control worst 100", tail_report.render(packet))
        del packet["result"]["scenarios"]["252"]["pairs"]["trend_126"]["bills_40"]
        with self.assertRaisesRegex(ValueError, "Missing paired"):
            tail_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(tail_report.render(fixture()))
