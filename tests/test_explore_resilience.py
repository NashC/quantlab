"""P31 report and freeze checks using synthetic receipts only."""
from argparse import Namespace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import explore_resilience as workflow, resilience_report, resilience_study as study


def fixture():
    row = dict(cagr=".05", max_drawdown=".12", ending_wealth_usd="22000", cost_usd="12", turnover="3")
    cases = dict.fromkeys([*study.SCENARIOS, "matched"], row)
    omissions = dict.fromkeys([*map(str, range(2008, 2026)), "2008–2009"], ".02")
    stats = dict(omissions=omissions, low="-.01", high=".06", adjusted_p=".55")
    accounts = {k: dict(benchmark=b, cases=cases, max_exposure_error="0", mean_weights={"SPY": ".4"},
                        matched_targets={"SPY": ".4"}) for k, b in study.design().items()}
    screen = dict(instruments={"SPY": dict(warnings=["<img>"])})
    body = dict(accounts=accounts, statistics=dict.fromkeys(accounts, stats),
                controls=dict.fromkeys(["equal", "bills_40"], row), dynamic_sha256="a"*64,
                screens=dict(signal_screen=screen), retrospective=True, prospective_approved=False, research_authorized=False)
    return dict(research_authorized=False, plan_sha256="b"*64, result=body)


class WorkflowTests(unittest.TestCase):
    def test_complete_report(self):
        payload = fixture()
        html = resilience_report.render(payload)
        self.assertNotIn("<img>", html)
        self.assertIn("Trend · 126 ★", html)
        self.assertEqual(html.count("<details>"), 10)
        payload["result"]["accounts"]["trend_126"]["max_exposure_error"] = ".1"
        with self.assertRaises(ValueError):
            resilience_report.render(payload)

    def test_freeze_and_replay(self):
        with TemporaryDirectory() as tmp, patch.object(workflow, "_provenance", return_value=dict(dirty=False)), \
                patch.object(workflow, "_prepare") as prep, patch.object(study, "evaluate") as run:
            root = Path(tmp)
            folder = root / "resilience"
            body = fixture()["result"]
            policy = dict(dynamic_sha256="a"*64, benchmarks=study.design(), screens=body["screens"])
            prep.return_value = policy, dict(signal_screen={}, score_screen={}), {}
            run.return_value = body
            def step(name, key=None):
                return workflow.process(root, folder, Namespace(step=name, dynamic_sha256="a"*64, sha256=key))
            key = step("freeze")["sha256"]
            run.assert_not_called()
            with patch.dict(policy, draws=1), self.assertRaisesRegex(ValueError, "policy"):
                step("run", key)
            result = step("run", key)
            self.assertEqual(step("replay", result["sha256"]), dict(result, state="REPLAY_VERIFIED"))
            with patch.dict(body, changed=True), self.assertRaisesRegex(ValueError, "differs"):
                step("replay", result["sha256"])


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(resilience_report.render(fixture()))
