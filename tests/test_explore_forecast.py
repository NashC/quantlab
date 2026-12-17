"""P22 synthetic full-period integration, frozen settings, failure cases and offline dashboard."""

from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import explore_forecast as forecast, forecast_report, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.strategy_account import ledger
from test_robust_cases import panel


def fixture(root):
    data = panel()
    trial = dict(result=strategy_walk.evaluate(data, strategy_walk.policy("volatility", "a"*64)))
    targets = {c["fill_date"]: forecast.D(c["spy_weight"]) for c in trial["result"]["decisions"]}
    accounts = dict(base=trial["result"]["ledgers"]["strategy"], passive=trial["result"]["ledgers"]["benchmark"],
                    cost=ledger(data, targets, slippage_bp="10"))
    rows = [dict(key=k, ledger_sha256=digest(json_bytes(v))) for k, v in accounts.items()]
    vol = dict(trial_sha256=digest(json_bytes(trial)), rows=rows)
    body = dict(source_sha256="a"*64, rules=dict(volatility=vol), research_authorized=False,
                warnings=["Synthetic history", "</li><img src='https://example.invalid'>"])
    p20 = dict(result=body, research_authorized=False)
    pin = forecast._put(root / "robustness", p20)
    return pin, (p20, trial, data)


class ForecastWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.folder = cls.root / "forecasts"
        cls.pin, cls.inputs = fixture(cls.root)
        cls.creator = dict(dirty=False, commit="fixture")
        cls.enterClassContext(patch.object(forecast, "_provenance", return_value=cls.creator))
        cls.read = cls.enterClassContext(patch.object(forecast.explore_robustness, "replay_panel",
                                                      return_value=cls.inputs))
        cls.frozen = cls.step("freeze", robustness_sha256=cls.pin)
        cls.read.assert_not_called()
        cls.run_data = cls.step("run", sha256=cls.frozen["sha256"])

    @classmethod
    def step(cls, name, **kwargs):
        return forecast.process(cls.root, cls.folder, Namespace(step=name, **kwargs))

    def test_full_replay_and_non_overlapping_windows(self):
        replay = self.step("replay", sha256=self.run_data["sha256"])
        self.assertEqual(replay, dict(self.run_data, state="REPLAY_VERIFIED"))
        packet = forecast._get(self.folder, replay["sha256"])
        result = packet["result"]
        acc = result["accuracy"]
        self.assertEqual((len(result["predictions"]), len(acc["windows"])), (108, 107))
        self.assertEqual(acc["windows"][-1]["next_fill_date"], acc["excluded_fill_date"])
        self.assertEqual(len(acc["leave_one_year_out"]), 9)
        self.assertEqual(len(result["accounts"]), 6)
        self.assertEqual(len(result["review"]["checks"]), 6)
        page = Path(replay["results"]).read_text()
        self.assertIn(replay["sha256"], page)
        self.assertNotIn("<img", page)
        self.assertIn("default-src 'none'", page)
        with self.assertRaises(ValueError):
            forecast_report.render(dict(packet, research_authorized=True))

    def test_altered_method_and_revision_rejected_before_scoring(self):
        plan = forecast._get(self.folder, self.frozen["sha256"])
        plan["policy"]["decay"] = "0.95"
        with patch.object(forecast.explore_robustness, "replay_panel") as read:
            with self.assertRaisesRegex(ValueError, "protocol"):
                self.step("run", sha256=forecast._put(self.folder, plan))
            for change in (dict(dirty=True), dict(commit="other")):
                with patch.dict(self.creator, change), self.assertRaisesRegex(ValueError, "revision|clean"):
                    self.step("run", sha256=self.frozen["sha256"])
            read.assert_not_called()

    def test_changed_source_or_receipt_rejected(self):
        source, trial, data = self.inputs
        altered = dict(trial, result=dict(trial["result"], rule="momentum"))
        with patch.object(forecast.explore_robustness, "replay_panel", return_value=(source, altered, data)):
            with self.assertRaisesRegex(ValueError, "frozen source"):
                self.step("run", sha256=self.frozen["sha256"])
        packet = forecast._get(self.folder, self.run_data["sha256"])
        packet["result"]["accuracy"]["overall"]["ewma_mae"] = "0"
        key = forecast._put(self.folder, packet)
        with self.assertRaisesRegex(ValueError, "differs from replay"):
            self.step("replay", sha256=key)
        self.assertFalse((self.folder / (key + ".html")).exists())

    def test_lower_error_alone_is_insufficient(self):
        result = forecast._get(self.folder, self.run_data["sha256"])["result"]
        acc = deepcopy(result["accuracy"])
        for s in [acc["overall"], *acc["leave_one_year_out"].values()]:
            s["mae_diff"] = "-0.01"
        for row in result["accounts"]:
            row["summary"].update(ending_wealth_usd="10000", max_drawdown="0.10")
        self.assertTrue(forecast._review(acc, result["accounts"])["all_passed"])
        next(r for r in result["accounts"] if r["key"] == "ewma" and r["slippage_bp"] == "10")[
            "summary"]["max_drawdown"] = "0.11"
        self.assertFalse(forecast._review(acc, result["accounts"])["all_passed"])


if __name__ == "__main__":
    try:
        ForecastWorkflowTests.setUpClass()
        Path(sys.argv[1]).write_bytes(Path(ForecastWorkflowTests.run_data["results"]).read_bytes())
    finally:
        ForecastWorkflowTests.doClassCleanups()
