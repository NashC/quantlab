from copy import deepcopy
import unittest
from unittest.mock import patch

import test_explore_studio
from quantlab import batch_plan


class BatchPlanTests(unittest.TestCase):
    def setUp(self):
        self.fx = test_explore_studio.StudioTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        first = self.fx.request
        second = deepcopy(first)
        second["name"] = "Quarterly"
        second["portfolio"]["frequency"] = "quarterly"
        self.plan = dict(schema=1, question="Reset frequency", variants=[first,second])

    def test_duplicates_and_changed_terms(self):
        for k,v in (("name","Two paths"), ("fee_bp","9"), ("starting_cash_usd","12000"),
                    ("portfolio", self.fx.request["portfolio"])):
            bad = deepcopy(self.plan)
            bad["variants"][1][k] = v
            with self.assertRaises(ValueError):
                batch_plan.validate(bad)

    def test_preview_without_scoring_and_offline_replay(self):
        call = self.fx.app.call
        key = call("/api/catalog", {})["catalog_id"]
        with self.assertRaisesRegex(ValueError,"Reload"):
            call("/api/batch-preview", self.plan, "stale")
        with patch("quantlab.research_engine.simulate", side_effect=AssertionError):
            self.assertEqual(call("/api/batch-preview", self.plan, key)["state"], "READY")
            gap = deepcopy(self.plan)
            for variant in gap["variants"]:
                variant["portfolio"]["weights"] = {"QQQ":"70","GAP":"30"}
            blocked = call("/api/batch-preview", gap, key)
            self.assertEqual(blocked["state"], "BLOCKED")
            self.assertIn("2025-04-01", blocked["html"])
            self.assertEqual(call("/api/batch-run", gap, key)["state"], "BLOCKED")
        run = call("/api/batch-run", self.plan, key)
        self.fx.fx.database.unlink()
        self.assertEqual(len(call("/api/catalog", {})["batches"]), 2)
        self.assertEqual(call("/api/batch-open", {"id":run["id"]}), run)

    def test_single_panel_before_simulation(self):
        call = self.fx.app.call
        key = call("/api/catalog", {})["catalog_id"]
        with self.assertRaisesRegex(ValueError, "Reload"):
            call("/api/eligibility", self.fx.request, "stale")
        with patch("quantlab.research_engine.simulate", side_effect=AssertionError):
            result = call("/api/eligibility", self.fx.request, key)
            self.assertFalse(result["research_authorized"])
            self.assertEqual((result["state"],result["common_sessions"]), ("READY",3))
            request = deepcopy(self.fx.request)
            request["portfolio"]["weights"] = {"MISSING":"100"}
            blocked = call("/api/eligibility", request, key)
            self.assertEqual(blocked["state"],"BLOCKED")
            self.assertIn("Missing responses", blocked["html"])
        self.assertEqual(call("/api/catalog", {})["saved"], [])
