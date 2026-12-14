"""Offline integration of scoped checks, evidence and the private report."""

import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import date
from unittest.mock import patch

import test_historical_pilot as fixtures
from quantlab import study_review as review
from quantlab.codec import digest, json_bytes
from quantlab.history_events import _Ledger
from test_history_qualification import DAYS


class StudyReviewTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.HistoricalPilotTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.home = fixture.home
        self.args = dict(snapshot=fixture.primary, reference=fixture.snapshot(), events=fixture.issuer)
        self.enterContext(patch.object(review, "LAST", DAYS[-1]))
        self.enterContext(patch.object(review.study_registration, "LAST", DAYS[-1]))

    def test_read_only_qualification_and_independent_routes(self):
        def state():
            return {p: digest(p.read_bytes()) for p in self.home.rglob("*") if p.is_file()}
        before = state()
        result = review.review(self.home, **self.args)
        self.assertEqual(state(), before)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["routes"]["fixed_spy_bil"]["symbols"], ["BIL", "SPY"])
        self.assertEqual(result["routes"]["treasury"]["qualification_status"], "PASS")
        # A legacy single timestamp can pass the old check. Require both receipts for review.
        self.assertEqual(result["routes"]["treasury"]["status"], "BLOCKED")
        self.assertEqual(result["routes"]["fixed_spy_bil"]["qualification_status"], "BLOCKED")
        self.assertIn("receipt", result["routes"]["treasury"]["review_holds"][0])
        self.assertEqual(result["priorities"][0]["scope"], "Both studies")
        self.assertFalse(result["research_authorized"])
        self.assertIsNone(result["historical_decision"])
        self.assertIsNone(result["cash"])
        self.assertEqual(result["quotes"]["findings"], [])
        self.assertIn("Staged dividend comparison omitted", review.render(result))
        self.assertIn(digest(json_bytes(result)), review.render(result))

    def test_scope_drift_and_changed_issuer_refuse_report(self):
        result = review.review(self.home, **self.args)
        for field, key, value in (("splits", "split_through", date(2007, 6, 1)),
                                  ("provenance", "snapshot", "wrong"),
                                  ("treasury", "status", "BLOCKED"),
                                  ("fixed_spy_bil", "evidence", {"evidence.json": "changed"}),
                                  ("fixed_spy_bil", "research_authorized", True)):
            pieces = deepcopy(result)
            pieces[field][key] = value
            with self.subTest(field=field, key=key), self.assertRaises(ValueError):
                review._join(pieces["treasury"], pieces["treasury_preflight"], pieces["fixed_spy_bil"],
                             pieces["provenance"], pieces["splits"], None, snapshot=self.args["snapshot"],
                             reference=self.args["reference"], paired_inventory=None, dividend_inventory=None)
        with self.assertRaisesRegex(ValueError, "both staged"):
            review.review(self.home, **self.args, paired_inventory="a" * 64)
        with self.assertRaisesRegex(ValueError, "does not match"):
            review.review(self.home, **self.args, paired_inventory="a" * 64, dividend_inventory="b" * 64)

    def test_additional_conflicts_only_hold_the_affected_route(self):
        result = review.review(self.home, **self.args)
        # Isolate routing on two hypothetical passes. Never publish these inputs.
        pair = dict(result["fixed_spy_bil"], status="PASS", blockers=[])
        splits = result["splits"]
        def routes(cash=None, decisions=None):
            return review._routes(result["treasury"], result["treasury_preflight"], pair, {"blockers": []},
                                  splits, cash, decisions or {})
        self.assertEqual(routes()["treasury"]["status"], "OWNER_REVIEW")
        revised = {"IEF": {"unresolved": [{"date": DAYS[1], "kind": "cash", "status": "CORRECTED"}]}}
        self.assertEqual(routes(decisions=revised)["treasury"]["status"], "BLOCKED")
        cash = dict(findings=[dict(symbol="IEF", date=DAYS[1], classification="omission_supported")],
                    funds={s: dict(review_issues=[]) for s in review.SYMBOLS})
        self.assertEqual(routes(cash)["treasury"]["status"], "BLOCKED")
        self.assertEqual(routes(cash)["fixed_spy_bil"]["status"], "OWNER_REVIEW")
        cash["findings"].clear()
        cash["funds"]["SPY"]["review_issues"].append("Staged adjustment misses an earlier close")
        self.assertTrue(all(r["status"] == "BLOCKED" for r in routes(cash).values()))
        splits["funds"]["SPY"]["conflicts"] = [dict(date="2007-06-01")]
        self.assertEqual(routes()["treasury"]["status"], "BLOCKED")
        self.assertEqual(routes()["fixed_spy_bil"]["status"], "OWNER_REVIEW")
        splits["funds"]["SPY"]["conflicts"] = [dict(date=DAYS[1])]
        self.assertEqual(routes()["fixed_spy_bil"]["status"], "BLOCKED")

    def test_group_preserves_unknown_and_dated_reasons(self):
        groups = review._group(["SPY · 2007-05-30 dividend_mismatch", "SPY · 2007-05-31 dividend_mismatch",
                                "BIL · 2007-05-31 dividend_mismatch", "unexpected"])
        self.assertEqual(len(groups), 3)
        self.assertEqual(groups[0]["dates"], list(DAYS))
        self.assertEqual(groups[2]["reason"], "unexpected")

    def test_quotes_require_issuer_terms_and_prioritize_lasting_effects(self):
        days = [*DAYS, "2007-06-01", "2007-06-04"]
        panel = {s: [dict(date=d, close=str(100 + i)) for d in days] for i, s in enumerate(review.SYMBOLS)}
        other = deepcopy(panel)
        other["IEF"][1]["close"] = "102"
        other["SPY"][2]["close"] = "88"
        other["BIL"][3]["close"] = "101"
        terms = {s: dict(dividends=_Ledger(days[1], days[-1], "", {days[1]: "1"})) for s in review.SYMBOLS}
        findings = review._quotes(days, panel, other, terms)["findings"]
        self.assertEqual([r["kind"] for r in findings], ["endpoint", "reinvestment", "interim"])
        self.assertEqual(findings[1]["reinvestment_spread_bp"], "0.961262")
        self.assertIsNone(findings[0]["reinvestment_spread_bp"])
        del terms["IEF"]
        other["SPY"].pop()
        result = review._quotes(days, panel, other, terms)
        self.assertEqual(result["findings"][1]["kind"], "unknown")
        self.assertEqual(set(result["unavailable"]), {"IEF", "SPY"})

    def test_page_is_exclusive_private_and_escapes_dynamic_text(self):
        result = review.review(self.home, **self.args)
        result["priorities"][0]["issue"] = "<script>alert(1)</script>"
        page = self.home / "results.html"
        with patch.object(review, "review", return_value=result), patch.object(sys, "argv", [
                "review", "--snapshot", "a", "--reference", "b", "--events", "issuer", "--home", str(self.home),
                "--html", str(page)]), redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as blocked:
                review.main()
            self.assertEqual(blocked.exception.code, 2)
            self.assertEqual(json.loads(output.getvalue())["status"], "BLOCKED")
            original = page.read_text()
            self.assertNotIn("<script", original)
            self.assertIn("&lt;script&gt;", original)
            self.assertEqual(page.stat().st_mode & 0o077, 0)
            with self.assertRaises(SystemExit) as collision:
                review.main()
            self.assertEqual(collision.exception.code, 1)
            self.assertEqual(page.read_text(), original)

    def test_private_handoff_binds_exact_qualifications_and_scopes_retries(self):
        result = review.review(self.home, **self.args)
        page = self.home / "private"
        revision = dict(commit="ref", dirty=False, code_sha256="code", lock_sha256="lock", python="3.13")
        result["quotes"]["findings"] = [dict(symbol=s, date=DAYS[1], kind="reinvestment",
                                            high_over_low_gap_bp="1", reinvestment_spread_bp=".1")
                                         for s in ("IEF", "SPY")]
        tasks = result["priorities"] = review._priorities(
            result["provenance"], result["splits"], None, result["fixed_spy_bil"], result["quotes"],
            result["treasury_preflight"], {})
        for name, route in result["routes"].items():
            route["priority_ids"] = [t["priority"] for t in tasks if name in t["routes"]]
        review._bundle(page, result, revision)
        for line in (page / "SHA256SUMS").read_text().splitlines():
            sha, filename = line.split()
            self.assertEqual(sha, digest((page / filename).read_bytes()))
            self.assertFalse((page / filename).stat().st_mode & 0o077)
        for name in ("Q1", "Q2"):
            row = json.loads((page / f"{name}.json").read_bytes())
            self.assertEqual(row["combined_review_sha256"], digest(json_bytes(result)))
            self.assertEqual(row["qualification_sha256"], digest(json_bytes(row["check"])))
            self.assertEqual(row["checkout"], revision)
            self.assertFalse(row["research_authorized"])
            self.assertEqual(any(t["scope"] == "IEF" for t in row["follow_up"]), name == "Q1")
            self.assertTrue(any(t["scope"] == "SPY" for t in row["follow_up"]))
        with self.assertRaises(FileExistsError):
            review._bundle(page, result, revision)
        result["fixed_spy_bil"]["status"] = "CHANGED"
        with self.assertRaisesRegex(ValueError, "qualification differs"):
            review._bundle(self.home / "other", result, revision)
        self.assertFalse((self.home / "other").exists())

    def test_changed_checkout_or_archive_destination_prevents_handoff(self):
        args = ["review", "--snapshot", "a", "--reference", "b", "--events", "issuer", "--home", str(self.home)]
        for dest in (self.home / "history" / "test", self.home / "changed"):
            with patch("sys.argv", args + ["--bundle", str(dest)]), redirect_stderr(io.StringIO()), \
                    patch.object(review, "_provenance", side_effect=[{"commit":"a"}, {"commit":"b"}]), \
                    patch.object(review, "review", return_value={}), self.assertRaises(SystemExit) as stopped:
                review.main()
            self.assertEqual(stopped.exception.code, 1)
            self.assertFalse(dest.exists())
