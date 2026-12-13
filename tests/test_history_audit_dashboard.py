"""Private historical audit dashboard tests with invented summaries only."""

import io
import stat
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from quantlab.codec import json_bytes
from quantlab.dashboard.history_audit import main, render_history_audit
from quantlab.history_coverage import STARTS


def synthetic_report():
    funds = {}
    for symbol in STARTS:
        pilot = symbol in {"SPY", "BIL", "IEF"}
        funds[symbol] = dict(
            pilot=pilot, blockers=["Check the share basis.", "Obtain the original issuer record."],
            prices=5, distributions=1, splits=0, compared=5, close_gaps=0, reversals=0,
            reference="Example reference", economic_flags=0, backward_flags=0,
            snapshot="a" * 64, receipt="b" * 64, paired_returns=4 if pilot else None,
            next_step=f"Check both {symbol} closes against the original delivery.",
        )
    funds["SPY"].update(close_gaps=2, reversals=1, economic_flags=1, extreme_ohl=1)
    funds["GLD"].update(compared=3, close_gaps=3, reversals=2, reference="Example sponsor")
    funds["TLT"].update(compared=0, close_gaps=None, reversals=None, reference=None)
    funds["IEF"].update(paired_returns=0, action_basis="CONDITIONAL", payment_issues={},
                        matched_payment_dates=1, payment_timing="MODELED", uncovered_split_intervals=4,
                        drift=dict(daily_flags=0, peak_date="2024-01-10", peak_bp="1.83", terminal_bp="-0.04"))
    return dict(schema=1, purpose="historical_audit", start="2024-01-08", through="2024-01-12",
                expected_sessions=5, status="BLOCKED", pilot_status="BLOCKED",
                research_authorized=False, funds=funds, pilot_blockers=["Missing paired data"],
                captures={"a" * 64: dict(status="BLOCKED", receipt="b" * 64, blockers=["Review volume"])})


class AuditViewTests(unittest.TestCase):
    def test_totals_cover_all_ten_and_separate_missing_from_disagreement(self):
        report = synthetic_report()
        page = render_history_audit(report)
        self.assertEqual(page, render_history_audit(report))
        self.assertEqual(page.count('class="detail"'), 10)
        self.assertIn("<strong>50</strong><small>50 expected rows", page)
        self.assertIn("<strong>43</strong><small>7 without a comparison", page)
        self.assertIn("<strong>5</strong><small>3 opposite price moves", page)
        self.assertIn("<strong>1</strong><small>0 under backward adjustment", page)
        self.assertIn("SPY, Disputed close evidence", page)
        self.assertIn("GLD, Partial close evidence", page)
        self.assertIn("TLT, Missing close evidence, 0 compared, — close gaps", page)
        self.assertIn("BIL, Aligned close evidence", page)
        self.assertIn("<dt>Paired adjusted returns</dt><dd>0 / 4", page)
        self.assertIn("<dt>Paired adjusted returns</dt><dd>Outside pilot", page)
        self.assertIn("Research is not authorized.", page)
        self.assertIn("Missing paired data", page)
        self.assertIn("Review volume", page)
        for row in report["funds"].values():
            row.update(reference=None, compared=0, close_gaps=None, reversals=None, extreme_ohl=None)
        self.assertIn("<strong>—</strong><small>— opposite price moves", render_history_audit(report))

    def test_payment_matching_is_distinct_from_split_coverage(self):
        report = synthetic_report()
        bil = report["funds"]["BIL"]
        bil.update(action_basis="CONDITIONAL", matched_payment_dates=1, payment_issues={"2024-01-11": {}},
                   distributions=2)
        page = render_history_audit(report)
        self.assertIn("<dt>Payment dates matched</dt><dd>1 / 2", page)
        self.assertIn("<dt>Issuer action coverage</dt><dd>Conditional", page)
        for bad in (dict(matched_payment_dates=4), dict(action_basis="APPROVED"), dict(payment_issues=[])):
            with self.subTest(change=bad), self.assertRaises(ValueError):
                report["funds"]["BIL"] = dict(bil, **bad)
                render_history_audit(report)

    def test_zero_overlap_and_pilot_are_separate(self):
        report = synthetic_report()
        report["funds"]["EFA"].update(compared=0, close_gaps=0, reversals=0)
        self.assertIn("EFA, Missing close evidence, 0 compared, — close gaps", render_history_audit(report))
        report.update(pilot_status="CHECKED", pilot_blockers=[])
        with self.assertRaises(ValueError):
            render_history_audit(report)
        report["funds"]["IEF"].update(paired_returns=4)
        self.assertIn("pilot checked", render_history_audit(report))

    def test_issuer_drift_is_visible_even_if_all_daily_gaps_are_small(self):
        report = synthetic_report()
        page = render_history_audit(report)
        self.assertIn("Peak cumulative drift</dt><dd>+1.83 bp", page)
        self.assertIn("Ending cumulative drift</dt><dd>-0.04 bp", page)
        self.assertIn("Issuer cash return flags</dt><dd>0", page)
        row = report["funds"]["IEF"]
        row["drift"]["peak_bp"] = "1.00001"
        self.assertIn("+1.00001 bp", render_history_audit(report))
        for change in (dict(peak_date="2024-01-07"), dict(peak_bp="NaN"), dict(terminal_bp="3"),
                       dict(daily_flags=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                report["funds"]["IEF"] = dict(row, drift=dict(row["drift"], **change))
                render_history_audit(report)
        for change in (dict(uncovered_split_intervals=0), dict(payment_timing="WITHHELD"),
                       dict(payment_issues={"2024-01-08": {}}, payment_timing="WITHHELD")):
            with self.assertRaises(ValueError):
                report["funds"]["IEF"] = dict(row, **change)
                render_history_audit(report)

    def test_evidence_tiers_reconcile_to_intervals_and_distinct_dates(self):
        report = synthetic_report()
        evidence = dict(reversals=3, unique_endpoints=5, material_endpoints=3,
                        material_by_tier={"printed": 1, "missing": 2}, both_direct=0)
        report["price_evidence"] = evidence
        self.assertIn("Missing <b>2</b>", render_history_audit(report))
        for change in (dict(unique_endpoints=7), dict(material_endpoints=4), dict(reversals=2),
                       dict(both_direct=True), dict(material_by_tier={"verified": 3})):
            with self.assertRaises(ValueError):
                render_history_audit(dict(report, price_evidence=dict(evidence, **change)))

    def test_invalid_authority_or_inconsistent_comparisons(self):
        for change in (dict(research_authorized=True), dict(status="PASS"), dict(expected_sessions=6),
                       dict(schema=True), dict(pilot_status="AUTHORIZED"), dict(funds={}),
                       dict(status="REVIEW"), dict(pilot_blockers=[]), dict(captures={}),
                       dict(start="2024-01-07"), dict(through="2024-01-13")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                render_history_audit(dict(synthetic_report(), **change))
        for change in (dict(compared=6), dict(reference=None), dict(close_gaps=True), dict(pilot=False),
                       dict(paired_returns=5), dict(reversals=5), dict(snapshot="g" * 64), dict(blockers="text")):
            report = synthetic_report()
            report["funds"]["SPY"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                render_history_audit(report)

    def test_untrusted_labels_are_text_and_unrelated_payload_is_excluded(self):
        report = synthetic_report()
        report["pilot_blockers"] = ["<script>pilot()</script>"]
        report["captures"]["a" * 64]["blockers"] = ["<script>capture()</script>"]
        report["funds"]["BIL"].update(blockers=['<script>fail()</script>'], next_step="<hidden>",
                                      reference="<svg>", extra="private attachment")
        page = render_history_audit(report)
        self.assertEqual(page.count("<script>"), 1)
        self.assertIn("&lt;script&gt;fail()&lt;/script&gt;", page)
        self.assertIn("&lt;hidden&gt;", page)
        self.assertIn("&lt;svg&gt;", page)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("private attachment", page)

    def test_private_cli_rejects_archive_git_symlink_clobber_and_duplicate_fields(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            root = Path(folder)
            source = root / "report.json"
            source.write_bytes(json_bytes(synthetic_report()))
            archive = root / "archive"
            archive.mkdir()
            git = root / "checkout"
            git.mkdir()
            (git / ".git").touch()
            link = root / "link.html"
            link.symlink_to(root / "missing.html")

            def invoke(out):
                with patch.dict("os.environ", QL_HOME=str(archive)), patch("sys.argv", [
                    "audit", "--input", str(source), "--out", str(out),
                ]):
                    main()

            output = root / "private.html"
            invoke(output)
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
            self.assertIn("SPY evidence", output.read_text())
            for path in (output, archive / "a.html", git / "a.html", root / "a.json", link):
                with self.assertRaises(SystemExit):
                    invoke(path)
            source.write_bytes(b'{"schema":1,' + source.read_bytes()[1:])
            with self.assertRaises(SystemExit):
                invoke(root / "new.html")
            self.assertFalse((root / "new.html").exists())
