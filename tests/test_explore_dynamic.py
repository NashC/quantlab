"""P30 end-to-end workflow with the synthetic P29 source and independent controls."""

from argparse import Namespace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import test_explore_history
import test_history_accounts
from quantlab import explore_dynamic as study
from test_dynamic_walk import panel


class DynamicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parent = test_explore_history.HistoricalComparisonTests
        cls.addClassCleanup(parent.doClassCleanups)
        parent.setUpClass()
        cls.key = parent.output["sha256"]
        cls.root, cls.creator = parent.root, parent.creator
        cls.folder = cls.root / "dynamic"
        cls.enterClassContext(patch.object(study, "_provenance", return_value=cls.creator))
        days = study.walk.sessions()
        signals = panel(days)
        scored = test_history_accounts.HistoryAccountTests.panel
        for symbol in signals:
            signals[symbol][-len(scored[symbol])+1:] = scored[symbol][1:]
        cls.warm = dict(parent.screen, expected=len(days), common=len(days))

        def screen(root, bundle, *, days):
            return (cls.warm, signals) if days[0] < "2008" else (parent.screen, scored)

        cls.enterClassContext(patch.object(study.explore_multi, "_screen", side_effect=screen))
        with patch.object(study.walk, "evaluate") as execute:
            cls.plan = cls.step("freeze")["sha256"]
            execute.assert_not_called()
        cls.output = cls.step("run", cls.plan)
        cls.body = study._get(cls.folder, cls.output["sha256"])["result"]

    @classmethod
    def step(cls, step, key=None):
        return study.process(cls.root, cls.folder, Namespace(step=step, sha256=key, history_sha256=cls.key))

    def test_controls_and_evidence(self):
        self.assertEqual(len(self.body["decisions"]), 216)
        for case in self.body["cases"]:
            self.assertEqual(len(case["accounts"]), 11)
            for a in case["accounts"].values():
                self.assertEqual(len(a["periods"]), 20)
                self.assertEqual(len(a["stress"]), 4)
        page = Path(self.output["results"]).read_text()
        self.assertIn("script-src 'sha256-", page)
        self.assertNotIn("<img>", page)
        self.assertIn(self.key, page)

    def test_swapped_stress_columns_rejected(self):
        from quantlab import dynamic_report
        case = self.body["cases"][0]
        account = case["accounts"]["relative_126"]
        with patch.dict(account, stress=account["stress"][::-1]), self.assertRaisesRegex(ValueError, "report"):
            dynamic_report._case(case)

    def test_frozen_inputs(self):
        with patch.dict(self.warm, state="BLOCKED"):
            self.assertEqual(self.step("freeze")["state"], "BLOCKED")
            with self.assertRaisesRegex(ValueError, "policy or coverage"):
                self.step("run", self.plan)
        plan = study._get(self.folder, self.plan)
        plan["policy"]["variants"]["trend"]["primary"] = 42
        with self.assertRaisesRegex(ValueError, "policy or coverage"):
            self.step("run", study._put(self.folder, plan))
        with patch.dict(self.creator, commit="other"), self.assertRaisesRegex(ValueError, "clean revision"):
            self.step("run", self.plan)

    def test_changed_result_rejected(self):
        changed = study._get(self.folder, self.output["sha256"])
        changed["result"]["decisions"][0]["signal_date"] = "2008-01-02"
        key = study._put(self.folder, changed)
        with patch.object(study, "_evaluate", return_value=self.body):
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                self.step("replay", key)
            self.assertFalse((self.folder / (key + ".html")).exists())
            self.assertEqual(self.step("replay", self.output["sha256"]), dict(self.output, state="REPLAY_VERIFIED"))


if __name__ == "__main__":
    try:
        DynamicTests.setUpClass()
        Path(sys.argv[1]).write_bytes(Path(DynamicTests.output["results"]).read_bytes())
    finally:
        DynamicTests.doClassCleanups()
