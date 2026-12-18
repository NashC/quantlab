"""P28 workflow on the synthetic P27 library, including a complete parent replay."""

from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import test_explore_multi
from quantlab import explore_equity as study


class EquityStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parent = test_explore_multi.MultiStudyTests
        cls.addClassCleanup(parent.doClassCleanups)
        parent.setUpClass()
        cls.root = parent.root
        cls.folder = cls.root / "equity"
        cls.creator = parent.creator
        cls.pin = parent.output["sha256"]
        cls.enterClassContext(patch.object(study, "_provenance", return_value=cls.creator))
        with patch.object(study.explore_multi, "replay") as read:
            cls.plan = cls.step("freeze")["sha256"]
            read.assert_not_called()
        cls.output = cls.step("run", cls.plan)
        cls.saved = study._get(cls.folder, cls.output["sha256"])

    @classmethod
    def step(cls, step, sha=None):
        return study.process(cls.root, cls.folder, Namespace(step=step, sha256=sha, multi_sha256=cls.pin))

    def test_screen_cases_and_controls(self):
        result = self.saved["result"]
        self.assertEqual(result["multi_sha256"], self.pin)
        self.assertEqual(len(result["targets"]), 12)
        self.assertEqual([c["cost_bp"] for c in result["cases"]], [5, 15])
        for case in result["cases"]:
            self.assertEqual(case["accounts"].keys(), result["targets"].keys())
            self.assertEqual(sum(case[k] for k in ("up_months", "down_months", "flat_months")), 72)
        page = Path(self.output["results"]).read_text()
        self.assertIn("script-src 'sha256-", page)
        self.assertNotIn("<img", page)
        self.assertIn(self.pin, page)

    def test_incomplete_parent_blocked_at_freeze(self):
        parent = self.root / "multi"
        damaged = study._get(parent, self.pin)
        del damaged["result"]["cases"][1]["accounts"]["benchmark"]["ledger_sha256"]
        with self.assertRaisesRegex(ValueError, "Invalid P27 source"):
            study._policy(self.root, study._put(parent, damaged))

    def test_reject_plan_changes_before_replay(self):
        with patch.object(study.explore_multi, "replay") as read:
            for field, value in (("fee_bp", "0"), ("targets", {}), ("start", "2021-01-04")):
                plan = study._get(self.folder, self.plan)
                plan["policy"][field] = value
                with self.assertRaisesRegex(ValueError, "protocol"):
                    self.step("run", study._put(self.folder, plan))
            with patch.dict(self.creator, commit="other"), self.assertRaisesRegex(ValueError, "revision"):
                self.step("run", self.plan)
            read.assert_not_called()

    def test_reject_modified_control_or_cost(self):
        case = self.saved["result"]["cases"][0]
        prior = test_explore_multi.MultiStudyTests.packet["result"]["cases"][0]
        with patch.dict(case["accounts"]["spy_80"], ledger_sha256="c"*64), self.assertRaisesRegex(ValueError, "Control"):
            study._replicate(case, prior)
        with patch.dict(case, cost_bp=15), self.assertRaisesRegex(ValueError, "cost"):
            study._replicate(case, prior)

    def test_regeneration_requires_exact_result(self):
        bad = deepcopy(self.saved)
        bad["result"]["cases"][1]["accounts"]["broad_60"]["max_drawdown"] = "1"
        key = study._put(self.folder, bad)
        with patch.object(study, "_evaluate", return_value=self.saved["result"]):
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                self.step("replay", key)
            self.assertEqual(self.step("replay", self.output["sha256"]),
                             dict(self.output, state="REPLAY_VERIFIED"))
        self.assertFalse((self.folder / (key+".html")).exists())


if __name__ == "__main__":
    try:
        EquityStudyTests.setUpClass()
        Path(sys.argv[1]).write_bytes(Path(EquityStudyTests.output["results"]).read_bytes())
    finally:
        EquityStudyTests.doClassCleanups()
