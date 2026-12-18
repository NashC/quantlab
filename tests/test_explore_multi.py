"""P27 workflow with synthetic ETF histories and an isolated library."""

from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import explore, explore_multi as study, strategy_walk
from test_multi_weights import fixture


class MultiStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.folder = cls.root / "multi"
        cls.creator = dict(dirty=False, commit="synthetic")
        cls.enterClassContext(patch.object(study, "_provenance", return_value=cls.creator))
        cls.pin = "a"*64
        study.explore_variants._folder(cls.root / "pins", create=True)
        cls.data = dict(scope=sorted("US:"+s for s in study.UNIVERSE), checkpoint={"responses": 42})
        inputs = dict(bundle_sha256=cls.pin, quality_sha256="b"*64)
        cls.enterClassContext(patch.object(study.explore_inputs, "read_bundle", return_value=(cls.data, inputs)))
        days = strategy_walk.sessions()
        sample = fixture(days)
        panel = {s: sample.get(s, sample["SPY"]) for s in study.UNIVERSE}
        cls.report = dict(state="READY", common_sessions=days, limitations=["Previously seen"],
                          instruments={k: dict(observed_sessions=len(days), missing_sessions=[], unusable_sessions=[],
                                               blockers=[], warnings=["</script><img src='https://example.invalid'>"])
                                       for k in cls.data["scope"]})
        cls.enterClassContext(patch.object(explore, "inspect_panel", return_value=(cls.report, panel)))
        cls.plan = cls.step("freeze")["sha256"]
        cls.output = cls.step("run", cls.plan)
        cls.packet = study._get(cls.folder, cls.output["sha256"])

    @classmethod
    def step(cls, step, sha=None):
        args = Namespace(step=step, sha256=sha, bundle_sha256=cls.pin, database=None, quality_snapshot=None)
        return study.process(cls.root, cls.folder, args)

    def test_full_results_and_replay(self):
        body = self.packet["result"]
        self.assertEqual(len(body["decisions"]), 72)
        self.assertEqual([c["cost_bp"] for c in body["cases"]], [5, 15])
        for case in body["cases"]:
            self.assertEqual(len(case["accounts"]), 5)
        page = Path(self.output["results"]).read_text()
        self.assertNotIn("<img", page)
        self.assertIn("script-src 'sha256-", page)
        with patch.object(study, "_evaluate", return_value=body):
            self.assertEqual(self.step("replay", self.output["sha256"]),
                             dict(self.output, state="REPLAY_VERIFIED"))

    def test_missing_or_blocked_fund_cannot_change_universe(self):
        with patch.dict(self.data, scope=self.data["scope"][:-1]), self.assertRaisesRegex(ValueError, "universe"):
            self.step("freeze")
        with patch.dict(self.report, state="BLOCKED"), patch.dict(self.report["instruments"]["US:TLT"],
                                                                 blockers=["Missing session"]):
            blocked = self.step("freeze")
            self.assertNotIn("sha256", blocked)
            self.assertEqual(blocked["blocked"], ["TLT"])
            self.assertEqual(blocked["state"], "BLOCKED")
            with self.assertRaisesRegex(ValueError, "screen or policy"):
                self.step("run", self.plan)

    def test_misreported_session_count_blocks_freeze(self):
        with patch.dict(self.report["instruments"]["US:TIP"], observed_sessions=10):
            with self.assertRaisesRegex(ValueError, "coverage"):
                self.step("freeze")

    def test_changed_cost_code_and_receipt(self):
        plan = study._get(self.folder, self.plan)
        plan["policy"]["fee_bp"] = "0"
        with self.assertRaisesRegex(ValueError, "screen or policy"):
            self.step("run", study._put(self.folder, plan))
        with patch.dict(self.creator, commit="new"), self.assertRaisesRegex(ValueError, "revision"):
            self.step("run", self.plan)
        changed = deepcopy(self.packet)
        changed["result"]["cases"].pop()
        sha = study._put(self.folder, changed)
        with patch.object(study, "_evaluate", return_value=self.packet["result"]), \
                self.assertRaisesRegex(ValueError, "differs from replay"):
            self.step("replay", sha)
        self.assertFalse((self.folder / (sha+".html")).exists())


if __name__ == "__main__":
    try:
        MultiStudyTests.setUpClass()
        Path(sys.argv[1]).write_bytes(Path(MultiStudyTests.output["results"]).read_bytes())
    finally:
        MultiStudyTests.doClassCleanups()
