"""Check the exact decision boundary, action accounting, isolation and private exports."""

import json
import tempfile
import unittest
from decimal import Decimal, localcontext
from pathlib import Path
from unittest.mock import patch

from quantlab import research_engine, study_bridge, study_review, workspace, workspace_examples as examples
from quantlab import workspace_results as results
from quantlab.codec import digest, json_bytes


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.base / "archive"
        self.out = self.base / "pages"

    def test_threshold_is_inclusive_and_never_rounded_for_decision(self):
        passive = dict(max_drawdown="0.30", cagr="0.08")
        alternative = dict(max_drawdown="0.25", cagr="0.07")
        decision = dict(drawdown_relief="0.05", growth_cost="0.01", status="worth_observation")
        primary = dict(portfolios=dict(passive=passive, candidate=alternative))
        card = dict(question="Q1", result=dict(decision=decision, results={"5": primary}))
        self.assertIn("Consider", results._headline(card)[0])
        alternative.update(cagr="0.06999999999999999999999999999999999999")
        with self.assertRaises(ValueError):
            results._headline(card)
        decision.update(growth_cost="0.01000000000000000000000000000000000001", status="keep_passive")
        self.assertIn("Keep", results._headline(card)[0])

    def test_credit_cash_once_and_show_both_paths_without_ranking(self):
        panel = examples._panel(False)
        data = research_engine.simulate(panel, study_bridge.q2_config())
        # One share becomes two at $44 plus $1 per new share. No other return is earned.
        with localcontext(prec=60):
            entry = Decimal(10000) / Decimal("1.0005")
            for name in ("spy40", "spy60", "spy80", "spy100"):
                after = Decimal(data["ledgers"][name][1]["wealth_usd"])
                self.assertLess(abs(after - entry * (1 - Decimal(name[3:]) / 1000)), Decimal("1e-40"))
        card = examples.completed("Q2")
        page = results.render(card)
        self.assertIn("Descriptive comparison", page)
        self.assertIn("Reference prices", page)
        self.assertNotIn("Treasury", page)
        card["result"]["reference"]["spy60"]["max_drawdown"] = "1"
        with self.assertRaises(ValueError):
            results.render(card)

    def test_q2_reviews_direction_change_below_engine_threshold(self):
        card = examples.completed("Q2")
        receipt = card["result"]
        receipt["summary"]["spy80"]["max_drawdown"] = "0.08000001"
        receipt["summary"]["spy60"]["max_drawdown"] = "0.08"
        receipt["reference"]["spy80"]["max_drawdown"] = "0.07999999"
        receipt["reference"]["spy60"]["max_drawdown"] = "0.08"
        self.assertEqual(receipt["status"], "COMPLETE")
        self.assertEqual(study_bridge.q2_direction_changes(receipt), ["drawdown relief"])
        pins = card["pins"] | {"study": digest(json_bytes(receipt))}
        with patch("quantlab.research_workflow._read", return_value=receipt), patch(
            "quantlab.research_workflow.execute", return_value={"study_sha256": pins["study"], **receipt}
        ):
            status, verified = study_bridge._replay(self.home, None, "Q2", pins)
        self.assertEqual(status, "REVIEW")
        with self.assertRaises(ValueError):
            study_bridge._card("Q2", "COMPLETE", revision="synthetic", pins=pins, result=verified, synthetic=True)
        warning = study_bridge._card("Q2", "REVIEW", revision="synthetic", pins=pins, result=verified, synthetic=True)
        output = results.render(warning)
        self.assertIn("Decision withheld", output)
        self.assertIn("disagree on drawdown relief", output)
        self.assertEqual(warning["result"]["status"], "COMPLETE")
        receipt["reference"]["spy80"]["max_drawdown"] = "0.08"
        self.assertEqual(study_bridge.q2_direction_changes(receipt), ["drawdown relief"])

    def test_review_and_failed_replay_withhold_conclusions(self):
        self.assertEqual(workspace.export(self.home, self.out, demo="review"),
                         {"Q1": "REPLAY_FAILED", "Q2": "REVIEW"})
        self.assertNotIn("<table", (self.out / "Q1.html").read_text())
        self.assertFalse((self.out / "Q1.json").exists())
        page = (self.out / "Q2.html").read_text()
        self.assertIn("Decision withheld", page)
        self.assertNotIn("Descriptive comparison", page)
        self.assertEqual(page.count("<table>"), 2)
        self.assertNotIn("<form", (self.out / "designer.html").read_text())

    def test_exclusive_private_export_and_replayable_source(self):
        self.assertEqual(workspace.export(self.home, self.out, demo="complete"),
                         {"Q1": "COMPLETE", "Q2": "COMPLETE"})
        paths = list(self.out.iterdir())
        for p in [self.out, *paths]:
            self.assertEqual(p.stat().st_mode & 0o077, 0)
        files = {p.name: p.read_bytes() for p in paths if p.name != "SHA256SUMS"}
        self.assertEqual(study_review.checksums(files), (self.out / "SHA256SUMS").read_bytes())
        cards = json.loads(files["handoff.json"])
        for card in cards:
            q = card["question"]
            self.assertEqual(digest(files[q + ".json"]), card["pins"]["study"])
            self.assertEqual(files[q + ".html"].count(b'<th scope="row">'), 8)
        self.assertIn(b"Exact loss relief", files["Q1.html"])
        self.assertNotIn(b"Reference prices", files["Q1.html"])
        with self.assertRaises(ValueError):
            workspace.export(self.home, self.out, demo="mixed")

    def test_no_mixed_exports_or_dangling_context(self):
        for args in (dict(demo="mixed", bundle=self.base), dict(demo="mixed", registry=self.base)):
            with self.assertRaises(ValueError):
                workspace.export(self.home, self.out, **args)
        self.home.mkdir()
        with self.assertRaises(ValueError):
            workspace.export(self.home, self.home / "export", demo="mixed")
        with patch("quantlab.lineage._provenance", return_value=dict(commit="test", dirty=False)):
            self.assertEqual(workspace.export(self.home, self.out), dict(Q1="MISSING", Q2="MISSING"))
        self.assertNotIn(b'href="review.html', (self.out / "index.html").read_bytes())
        self.assertEqual(study_bridge.q2_config(), json.loads(
            (Path(__file__).parents[1] / "RESEARCH_AGENDA.md").read_text().split("```json")[1].split("```")[0]))
