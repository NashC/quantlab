"""P23 synthetic replay on a complete P22 study with its upstream P20 fixture."""

from argparse import Namespace
from decimal import Decimal as D
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import explore_diagnostics as study, explore_forecast
from test_explore_forecast import fixture


class DiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.folder = cls.root / "diagnostics"
        pin, inputs = fixture(cls.root)
        cls.creator = dict(dirty=False, commit="fixture")
        for module in (study, explore_forecast):
            cls.enterClassContext(patch.object(module, "_provenance", return_value=cls.creator))
        cls.enterClassContext(patch.object(explore_forecast.explore_robustness, "replay_panel", return_value=inputs))
        def source(step, **kwargs):
            return explore_forecast.process(cls.root, cls.root / "forecasts", Namespace(step=step, **kwargs))
        cls.original = source("run", sha256=source("freeze", robustness_sha256=pin)["sha256"])
        cls.pin = cls.original["sha256"]
        with patch.object(explore_forecast, "replay_ledgers") as read:
            cls.plan = cls.step("freeze", forecast_sha256=cls.pin)["sha256"]
            read.assert_not_called()
        cls.output = cls.step("run", sha256=cls.plan)

    @classmethod
    def step(cls, name, **kwargs):
        return study.process(cls.root, cls.folder, Namespace(step=name, **kwargs))

    def test_replay_keeps_source_and_reconciles_both_costs(self):
        verify = self.step("replay", sha256=self.output["sha256"])
        self.assertEqual(verify, dict(self.output, state="REPLAY_VERIFIED"))
        packet = study._get(self.folder, verify["sha256"])
        result = packet["result"]
        self.assertEqual(result["forecast_sha256"], self.pin)
        self.assertEqual(result["mae"]["observations"], 107)
        self.assertEqual([p["cost_bp"] for p in result["pairs"]], [5, 15])
        for pair in result["pairs"]:
            self.assertEqual(pair["growth"]["observations"], 108)
            rows = pair["attribution"]["years"]
            self.assertEqual(len(rows), 9)
            years = sum(D(y["difference_usd"]) for y in rows)
            self.assertLess(abs(years - D(pair["attribution"]["total"]["difference_usd"])), D("1e-19"))
        page = Path(verify["results"]).read_text()
        self.assertNotIn("<img", page)
        self.assertIn(self.pin, page)
        self.assertIn(verify["sha256"], page)
        self.assertIn("default-src 'none'", page)

    def test_protocol_changes_and_relinked_source_blocked_before_replay(self):
        plan = study._get(self.folder, self.plan)
        plan["policy"]["uncertainty"]["months"] = [3]
        packet = study._get(self.folder, self.output["sha256"])
        packet["result"]["forecast_sha256"] = "f"*64
        with patch.object(explore_forecast, "replay_ledgers") as read:
            with self.assertRaisesRegex(ValueError, "protocol"):
                self.step("run", sha256=study._put(self.folder, plan))
            with self.assertRaisesRegex(ValueError, "Different forecast"):
                self.step("replay", sha256=study._put(self.folder, packet))
            for change in (dict(dirty=True), dict(commit="other")):
                with patch.dict(self.creator, change), self.assertRaisesRegex(ValueError, "clean|revision"):
                    self.step("run", sha256=self.plan)
            read.assert_not_called()

    def test_changed_paths_fail_before_analysis(self):
        source = study._get(self.root / "forecasts", self.pin)
        fake = {(a["key"], a["slippage_bp"]): [] for a in source["result"]["accounts"]}
        with patch.object(explore_forecast, "replay_ledgers", return_value=(source, fake)):
            with self.assertRaisesRegex(ValueError, "trading path"):
                self.step("run", sha256=self.plan)

    def test_changed_result_cannot_generate_report(self):
        packet = study._get(self.folder, self.output["sha256"])
        packet["result"]["pairs"][1]["growth"]["blocks"][2]["lower"] = "999"
        key = study._put(self.folder, packet)
        with self.assertRaisesRegex(ValueError, "differs from replay"):
            self.step("replay", sha256=key)
        self.assertFalse((self.folder / (key + ".html")).exists())


if __name__ == "__main__":
    try:
        DiagnosticTests.setUpClass()
        Path(sys.argv[1]).write_bytes(Path(DiagnosticTests.output["results"]).read_bytes())
    finally:
        DiagnosticTests.doClassCleanups()
