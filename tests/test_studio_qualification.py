from unittest import TestCase
from unittest.mock import patch

import test_explore as fixtures
from quantlab import explore_inputs, strategy_walk, studio_qualification, world_handoff


class StudioQualificationTests(TestCase):
    def setUp(self):
        fx = self.fx = fixtures.ExplorationTests()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        self.spec = dict(schema=1, symbol="QQQ", reserve="BIL", signal="momentum",
                         lookback=252, cap_pct=80, fee_bp=5, rebalance="monthly", fill="next_close")
        self.days = ["2025-03-31", "2025-04-01", "2025-04-02"]

    def pin(self):
        return explore_inputs.pin(self.fx.database, self.fx.quality, self.fx.root,
                                  addresses=["US:BIL", "US:QQQ", "US:GAP"])

    def test_subset_warmup_and_missing_symbol(self):
        pin = self.pin()
        self.fx.database.unlink()
        report, panel = studio_qualification.qualify(pin, self.spec)
        self.assertEqual(report["state"], "BLOCKED")
        self.assertEqual(report["start"], "2015-12-31")
        self.assertTrue(report["blockers"])
        self.assertFalse(panel)
        with patch.object(strategy_walk, "sessions", return_value=self.days):
            report, panel = studio_qualification.qualify(pin, self.spec)
            self.assertEqual(report["state"], "READY")
            self.assertEqual(set(panel), {"QQQ", "BIL"})
            self.assertEqual(report["bundle_sha256"], pin.name)
            self.assertFalse(report["research_authorized"])
            self.assertNotIn("result", report)
            report, panel = studio_qualification.qualify(pin, dict(self.spec, symbol="SPY"))
            self.assertEqual(report["state"], "BLOCKED")
            self.assertIn("US:SPY", report["blockers"][0])
            self.assertFalse(report["common_sessions"])
            self.assertFalse(panel)

    def test_browser_binds_preflight_and_stops_before_scoring(self):
        from quantlab import explore_studio, explore_studio_rule
        studio = explore_studio.Studio(self.fx.root / "studio", bundle=self.pin())
        studio.startup_provenance = explore_studio_rule._provenance()
        def call(**kwargs):
            return studio.call("/api/strategy", kwargs)
        with patch.object(studio_qualification.studio_rules, "evaluate") as score:
            blocked = call(action="check", spec=self.spec)
            self.assertEqual(blocked["state"], "BLOCKED")
            self.assertNotIn("html", blocked)
            with patch.object(strategy_walk, "sessions", return_value=self.days):
                ready = call(action="check", spec=self.spec)
                self.assertEqual(ready["state"], "READY")
                with self.assertRaisesRegex(ValueError, "changed"):
                    call(action="run", spec=dict(self.spec, fee_bp=15),
                         preflight_sha256=ready["preflight_sha256"])
                with self.assertRaisesRegex(ValueError, "Unexpected"):
                    call(action="run", spec=self.spec)
            score.assert_not_called()

    def test_integrity_and_handoff_digest(self):
        folder = self.fx.root / "handoff"
        self.fx.source.chmod(0o600)
        expected = world_handoff.pin(self.fx.source, self.fx.database, ["US:QQQ", "US:BIL"], folder)
        with self.assertRaisesRegex(ValueError, "identity"):
            studio_qualification.qualify(folder, self.spec, "0"*64)
        with patch.object(strategy_walk, "sessions", return_value=self.days):
            report, _ = studio_qualification.qualify(folder, self.spec, expected)
            self.assertEqual(report["input_format"], "d5_handoff")
            self.assertEqual(report["state"], "READY")
        pin = self.pin()
        (pin / "dataset.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "changed"):
            studio_qualification.qualify(pin, self.spec)
