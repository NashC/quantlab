"""P29 integration with a synthetic 18-year panel and a pinned parent receipt."""

from argparse import Namespace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import test_history_accounts
from quantlab import equity_mix, explore_history as study, explore_multi


class HistoricalComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.folder = cls.root / "history"
        parent = cls.root / "equity"
        cls.creator = dict(dirty=False, commit="test")
        cls.enterClassContext(patch.object(study, "_provenance", return_value=cls.creator))
        fixture = test_history_accounts.HistoryAccountTests
        fixture.setUpClass()
        cls.screen = dict(state="READY", expected=4529, common=4529, inputs={"bundle_sha256": "a"*64},
                          instruments={s: dict(warnings=["<img>"], blockers=[]) for s in explore_multi.UNIVERSE},
                          limitations=["Previously seen history"])
        cls.enterClassContext(patch.object(explore_multi, "_screen", return_value=(cls.screen, fixture.panel)))
        policy = dict(bundle_sha256="a"*64, targets=equity_mix.targets(),
                      capture="sum_monthly_returns_by_spy_80_sign", sign_tolerance="1e-40")
        cls.enterClassContext(patch.object(study.explore_equity, "_policy", return_value=policy))
        body = dict(screen=cls.screen, multi_sha256="b"*64, targets=policy["targets"], retrospective=True,
                    cases=[dict(cost_bp=n, accounts=dict.fromkeys(policy["targets"])) for n in (5, 15)],
                    research_authorized=False, prospective_approved=False)
        source = dict(result=body, plan_sha256=study._put(parent, dict(policy=policy)), research_authorized=False)
        cls.key = study._put(parent, source)
        cls.parent = cls.enterClassContext(patch.object(study.explore_equity, "replay", return_value=source))
        cls.plan = cls.step("freeze")["sha256"]
        cls.parent.assert_not_called()
        cls.output = cls.step("run", cls.plan)
        cls.parent.assert_called_once_with(cls.root, cls.key)
        cls.packet = study._get(cls.folder, cls.output["sha256"])

    @classmethod
    def step(cls, step, key=None):
        return study.process(cls.root, cls.folder, Namespace(step=step, sha256=key, equity_sha256=cls.key))

    def test_linked_periods_and_report(self):
        for case in self.packet["result"]["cases"]:
            for account in case["accounts"].values():
                self.assertEqual(len(account["periods"]), 20)
                self.assertEqual(account["periods"][1]["start"], "2020-01-02")
                self.assertEqual(account["periods"][2]["total_return"], account["stress"][0]["total_return"])
        page = Path(self.output["results"]).read_text()
        self.assertIn(self.key, page)
        self.assertNotIn("<img>", page)
        self.assertIn("script-src 'sha256-", page)

    def test_reject_contradictory_annual_and_stress_evidence(self):
        from quantlab import history_periods
        account = self.packet["result"]["cases"][0]["accounts"]["spy_60"]
        for changes in (dict(start="2008-01-03"), dict(max_drawdown=".9"), dict(total_return=".5")):
            with patch.dict(account["stress"][0], changes), self.assertRaisesRegex(ValueError, "annual stress"):
                history_periods.audit_summary(account, account["periods"])

    def test_blocked_or_changed_policy(self):
        with patch.dict(self.screen, state="BLOCKED"), patch.dict(self.screen["instruments"]["TIP"], blockers=["gap"]):
            self.assertEqual(self.step("freeze")["blocked"], ["TIP"])
            with self.assertRaisesRegex(ValueError, "inputs or policy"):
                self.step("run", self.plan)
        plan = study._get(self.folder, self.plan)
        plan["policy"]["carry_holdings"] = False
        with self.assertRaisesRegex(ValueError, "inputs or policy"):
            self.step("run", study._put(self.folder, plan))
        with patch.dict(self.creator, commit="other"), self.assertRaisesRegex(ValueError, "clean revision"):
            self.step("run", self.plan)

    def test_replay_rejects_different_history(self):
        bad = study._get(self.folder, self.output["sha256"])
        bad["result"]["cases"][0]["accounts"]["spy_40"]["periods"][0]["cost_usd"] = "0"
        with patch.object(study, "_evaluate", return_value=self.packet["result"]):
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                self.step("replay", study._put(self.folder, bad))
            self.assertEqual(self.step("replay", self.output["sha256"]), dict(self.output, state="REPLAY_VERIFIED"))


if __name__ == "__main__":
    try:
        HistoricalComparisonTests.setUpClass()
        Path(sys.argv[1]).write_bytes(Path(HistoricalComparisonTests.output["results"]).read_bytes())
    finally:
        HistoricalComparisonTests.doClassCleanups()
