"""Exercise the private page via the same v2 exporter and CLI as a real run."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import test_explore as fixtures
from quantlab.codec import digest, json_bytes
from quantlab.records import read_json, record


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.ExplorationTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.root = self.fx.root
        self.enterContext(patch("quantlab.explore._provenance", return_value={}))

    def inputs(self, name="run", blocked=False):
        addresses = ["--address", "US:GAP"] if blocked else ["--address", "US:BIL", "--address", "US:QQQ"]
        bundle = self.fx.invoke("pin", *self.fx.inputs, *addresses, "--out", self.root)["bundle"]
        path = self.root / (name + ".json")
        self.fx.invoke(name, "--bundle", bundle, *self.fx.window, "--out", path, exit_code=2 if blocked else 0)
        return ["workspace", "--bundle", bundle, "--receipt", path]

    def publish(self, folder):
        for mode, blocked in (("run", False), ("check", True)):
            args = self.inputs(mode, blocked)
            self.fx.invoke(*args, "--out", folder / (mode + ".html"), exit_code=2 if blocked else 0)

    def test_publish_comparison_and_blocked_pages(self):
        self.publish(self.root)
        html = (self.root / "run.html").read_text()
        self.assertIn("Ledger replay matched", html)
        self.assertIn("Local pin", html)
        self.assertEqual(html.count(">Initial cash</td>"), 2)
        self.assertEqual(html.count(">Open</td>"), 2)
        self.assertEqual(html.count('data-session="0"'), 2)
        self.assertIn("Empty div response", html)
        self.assertNotIn(str(self.root), html)
        self.assertNotIn("open_price", html)
        self.assertNotIn("https://", html)
        self.assertEqual((self.root / "run.html").stat().st_mode & 0o077, 0)
        blocked = (self.root / "check.html").read_text()
        self.assertIn("No score", blocked)
        self.assertIn("2025-04-01", blocked)
        self.assertNotIn("<table", blocked)
        self.assertNotIn('id="paths"', blocked)

    def test_ready_without_a_run_shows_no_scores(self):
        args = self.inputs("check")
        target = self.root / "check.html"
        self.fx.invoke(*args, "--out", target)
        self.assertIn("Ready for comparison", target.read_text())
        self.assertNotIn("<table", target.read_text())
        self.fx.invoke(*args, "--out", target, exit_code=1)

    def test_resealed_ledger_and_hidden_warnings_never_render(self):
        args = self.inputs()
        original = args.pop()
        for case in ("wealth", "warning", "authorization", "manifest", "schema", "extra", "missing"):
            receipt = read_json(original)
            if case == "wealth":
                result = receipt["result"]
                ledger = result["ledgers"]["hold"]
                ledger[1]["wealth_usd"] = "99999999"
                result["summary"]["hold"]["ledger_sha256"] = digest(json_bytes(ledger))
                receipt["result_sha256"] = digest(json_bytes(result))
            elif case == "warning":
                receipt["instruments"]["US:BIL"]["warnings"] = []
            elif case == "schema":
                receipt["config"]["schema"] = True
            elif case == "extra":
                receipt["unexpected_score"] = "100"
            elif case == "missing":
                del receipt["provenance"]
            elif case == "authorization":
                receipt["research_authorized"] = True
            else:
                receipt["bundle_sha256"] = "0"*64
            bad = self.root / (case + ".json")
            record(bad, receipt)
            target = self.root / "rejected.html"
            self.fx.invoke(*args, bad, "--out", target, exit_code=1)
            self.assertFalse(target.exists())


if __name__ == "__main__":
    case = WorkspaceTests()
    try:
        case.setUp()
        case.publish(Path(sys.argv[1]))
    finally:
        case.doCleanups()
