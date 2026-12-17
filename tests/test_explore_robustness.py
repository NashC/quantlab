"""P20 freezes and replays all rows, including adverse variants and controls."""

from argparse import Namespace
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import explore_robustness as batch, explore_strategy, robust_matrix, strategy_walk
from quantlab.codec import json_bytes
from test_robust_cases import panel as synthetic


class RobustnessTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.folder = self.root / "robustness"
        self.trials = self.root / "strategies"
        self.creator = dict(commit="test", dirty=False)
        self.enterContext(patch.object(batch, "_provenance", return_value=self.creator))
        self.panel = synthetic()
        self.read = self.enterContext(patch.object(explore_strategy, "_panel", return_value=(self.panel, ["warning"])))
        policy = strategy_walk.policy("momentum", "a" * 64)
        trial = dict(creator=self.creator, frozen_utc="2026-01-01T00:00:00+00:00", policy=policy)
        self.plan = batch._put(self.trials, trial)
        body = dict(strategy_walk.evaluate(self.panel, policy), warnings=["warning"], research_authorized=False)
        self.original = dict(schema=1, plan_sha256=self.plan, result=body, research_authorized=False)
        self.key = batch._put(self.trials, self.original)

    def run_step(self, step, **values):
        return batch.process(self.root, self.trials, self.folder, Namespace(step=step, **values))

    def test_freeze_replay_and_linked_volatility(self):
        plan = self.run_step("freeze", momentum_sha256=self.key)
        self.read.assert_not_called()
        run = self.run_step("run", sha256=plan["sha256"])
        self.assertEqual(run["comparisons"], 22)
        self.assertIn("warning", Path(run["results"]).read_text())
        packet = batch._get(self.folder, run["sha256"])
        self.assertFalse(packet["research_authorized"])
        for rule, group in packet["result"]["rules"].items():
            self.assertEqual(group["trial_sha256"], self.key if rule == "momentum" else run["volatility_sha256"])
            rows = {r["key"]: r for r in group["rows"]}
            self.assertEqual(len(rows), 11)
            self.assertEqual(len(rows["base"]["folds"]), 9)
            mean = lambda k: D(rows[k]["summary"]["mean_spy_weight"])
            self.assertLess(abs(mean("matched") - mean("base")), D("1e-9"))
            self.assertEqual(rows["cost"]["targets"], rows["base"]["targets"])
            self.assertGreater(D(rows["cost"]["summary"]["cost_usd"]), D(rows["base"]["summary"]["cost_usd"]))
            self.assertEqual(len(rows["quarterly"]["targets"]), 36)
            self.assertEqual(rows["lagged"]["targets"]["2017-01-03"], "0.8")
            self.assertEqual(rows["base"]["stress"][0]["start"], "2020-02-19")
        replay = self.run_step("replay", sha256=run["sha256"])
        self.assertEqual(replay["state"], "REPLAY_VERIFIED")
        self.assertEqual(self.read.call_count, 2)
        linked = batch._get(self.trials, run["volatility_sha256"])
        self.assertEqual(linked["plan_sha256"], plan["volatility_plan_sha256"])
        key, body = explore_strategy.replay(self.root, self.trials, run["volatility_sha256"])
        self.assertEqual(json_bytes(body), json_bytes(linked["result"]))

    def test_tampered_plan_or_code_cannot_start(self):
        result = self.run_step("freeze", momentum_sha256=self.key)
        plan = batch._get(self.folder, result["sha256"])
        plan["settings"]["stress"].pop()
        with self.assertRaisesRegex(ValueError, "sensitivity"):
            self.run_step("run", sha256=batch._put(self.folder, plan))
        self.creator["dirty"] = True
        with self.assertRaisesRegex(ValueError, "revision"):
            self.run_step("run", sha256=result["sha256"])
        self.read.assert_not_called()

    def test_rehashed_momentum_result_cannot_replace_original(self):
        self.original["result"]["summary"]["strategy"]["max_drawdown"] = "0"
        key = batch._put(self.trials, self.original)
        frozen = self.run_step("freeze", momentum_sha256=key)
        with patch.object(robust_matrix, "compare") as compare, self.assertRaisesRegex(ValueError, "Original P19"):
            self.run_step("run", sha256=frozen["sha256"])
        compare.assert_not_called()
        self.assertFalse(list(self.folder.glob("*.html")))

    def test_raw_audit_rejects_same_close_and_lookahead(self):
        settings = batch.robust_cases.cases("volatility")["delay"]
        targets = batch.robust_cases.targets(self.panel, "volatility", settings)
        targets["2017-02-01"] = targets.pop("2017-02-02")
        with self.assertRaisesRegex(ValueError, "independent"):
            robust_matrix._check_orders(self.panel["SPY"], settings, "volatility", targets)
