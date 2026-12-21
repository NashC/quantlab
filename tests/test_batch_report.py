from copy import deepcopy
import unittest

import test_explore_studio
from quantlab import batch_report, explore_variants
from quantlab.codec import digest, json_bytes


class BatchReportTests(unittest.TestCase):
    def build(self, blocked=False):
        fx = test_explore_studio.StudioTests()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        if blocked:
            fx.request["portfolio"]["weights"] = {"GAP":"100"}
        other = deepcopy(fx.request)
        other["portfolio"]["frequency"] = "quarterly"
        other["name"] = "Another <script>"
        plan = dict(schema=1, question="Do costs matter?", variants=[fx.request, other])
        reports = [explore_variants.run(fx.library, req, database=fx.fx.database,
                                        quality=fx.fx.quality) for req in plan["variants"]]
        return plan,reports

    def test_results(self):
        plan, reports = self.build()
        html = batch_report.render("a"*64, plan, reports)
        self.assertIn("Another &lt;script&gt;", html)
        self.assertIn("Calendar returns", html)
        self.assertNotIn("<script>", html)
        report = reports[1]
        report["result"]["summary"]["portfolio"]["cost_usd"] = "123"
        report["result_sha256"] = digest(json_bytes(report["result"]))
        with self.assertRaisesRegex(ValueError,"cost_usd"):
            batch_report.render("a"*64, plan, reports)

    def test_blocked(self):
        plan, reports = self.build(True)
        html = batch_report.render("b"*64, plan, reports)
        self.assertIn("2025-04-01", html)
        self.assertIn("Blocked", html)
        self.assertNotIn("Calendar returns", html)
        reports[0]["result"] = {}
        with self.assertRaisesRegex(ValueError, "Blocked score"):
            batch_report.render("b"*64, plan, reports)
