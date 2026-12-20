import sys
import unittest
from pathlib import Path

from quantlab import explore_quote_plan, quote_plan_report, quote_coverage


def fixture():
    policy = dict(research_authorized=False, prospective_approved=False, retrospective=True,
                  liquidity_sha256="a"*64, quotes_sha256=None, order_cost_bp=5, window_seconds=60)
    targets = [dict(symbol="BIL", session="2025-01-02", close_utc="2025-01-02T21:00:00Z",
                    orders=dict.fromkeys(quote_plan_report.NAMES, "123.45"), quote_utc=None)]
    return dict(plan_sha256="c"*64, research_authorized=False,
                result=dict(policy=policy, targets=targets, coverage=quote_coverage.evaluate(targets)))


class PlanTests(unittest.TestCase):
    def test_shared_request_redacts_positions(self):
        packet = fixture()
        self.assertEqual(explore_quote_plan.export(packet["result"]["targets"]),
                         b"symbol,session,close_utc\nBIL,2025-01-02,2025-01-02T21:00:00Z\n")
        self.assertIn("No quotes supplied", quote_plan_report.render(packet))
        packet["result"]["targets"][0]["quote_utc"] = "2025-01-02T20:59:59Z"
        with self.assertRaises(ValueError):
            quote_plan_report.render(packet)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(quote_plan_report.render(fixture()))
