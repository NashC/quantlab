from pathlib import Path
import unittest
from unittest.mock import patch

import test_explore
from quantlab import explore_studio, studio_coverage


class CoverageTests(unittest.TestCase):
    def setUp(self):
        fx = self.fx = test_explore.ExplorationTests()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        self.source = dict(database=fx.database, quality=fx.quality)
        self.checkpoint, _ = explore_studio.catalog(**self.source)
        self.dates = dict(start="2025-03-31", through="2025-04-02")

    def test_structural_screen_and_pinned_parity(self):
        with patch("quantlab.research_engine.simulate", side_effect=AssertionError):
            report = studio_coverage.screen(self.dates, self.checkpoint, **self.source)
        self.assertEqual((report["examined"], report["candidates"]), (6, 2))
        self.assertEqual(report["state"], "COVERAGE_ONLY")
        self.assertFalse(report["research_authorized"])
        self.assertEqual(report["exclusion_counts"]["missing split_rows response"], 1)
        self.assertIn("missing_sessions", report["exclusion_counts"])
        pin = self.fx.invoke("pin", *self.fx.inputs, "--address", "US:GAP",
                             "--address", "US:QQQ", "--out", self.fx.root)["bundle"]
        self.fx.database.unlink()
        self.fx.quality.unlink()
        offline = studio_coverage.screen(self.dates, self.checkpoint, bundle=Path(pin))
        self.assertEqual(offline["candidates"], 1)
        self.assertEqual(offline["instruments"],
                         [i for i in report["instruments"] if i["code"] in ("GAP", "QQQ")])
        with self.assertRaisesRegex(ValueError, "Reload"):
            studio_coverage.screen(self.dates, {}, bundle=Path(pin))

    def test_reject_stale_checkpoint_and_invalid_window(self):
        with self.assertRaisesRegex(ValueError, "Reload"):
            studio_coverage.screen(self.dates, dict(self.checkpoint, responses=1), **self.source)
        for request in (dict(self.dates, start="2025-03-30"), dict(self.dates, years=1)):
            with self.assertRaises(ValueError):
                studio_coverage.screen(request, self.checkpoint, **self.source)
