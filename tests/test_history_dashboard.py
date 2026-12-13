"""Historical dashboard regressions with invented ETF observations only."""

import tempfile
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.history_coverage import STARTS, coverage
from quantlab.history_dashboard import render_history_dashboard
from quantlab.history_qualification import qualify


def sample_report(folder, *, days=("2007-05-30", "2007-06-01", "2007-06-04")):
    receipt = dict(source="EODHD", status="collected", files={})
    bars = [dict(date=day, open=100, high=100, low=100, close=100, adjusted_close=100, volume=25)
            for day in days]
    for symbol, responses in [
        ("BIL", dict(eod=bars, div=[dict(date=days[-1], currency="USD", unadjustedValue=0.75)], splits=[])),
        ("QQQ", dict(eod=[dict(row, volume=12) for row in bars])),
    ]:
        for kind, rows in responses.items():
            name = f"{symbol}-{kind}.json"
            data = json_bytes(rows)
            (folder / name).write_bytes(data)
            receipt["files"][name] = dict(sha256=digest(data), rows=len(rows), first=days[0], through=days[-1],
                                           received="2007-06-04T22:00:00Z")
    (folder / "receipt.json").write_bytes(json_bytes(receipt))
    key, _ = capture(folder, "EODHD", [folder], date.fromisoformat(days[-1]))
    return qualify(folder, key)


def staged_files():
    funds = {symbol: dict(raw=None, adj=None, dividends=None) for symbol in STARTS}
    for fund in funds.values():
        fund["window_pairs"] = dict(sessions=0, expected_sessions=4, adjacent_returns=0, expected_returns=3,
                                    first_unpaired="2007-05-30")
    funds["SPY"].update(
        raw=dict(coverage("SPY", [date(2007, 6, 4)], through=date(2007, 6, 4)), invalid_bars=["2007-06-04"],
                 window_sessions=4, window_usable=0, window_missing=3, window_invalid=1),
        dividends=dict(rows=1, first="2007-06-04", last="2007-06-04",
                       compared=1, matched=0, missing_provider=0, missing_independent=0, different_amount=1,
                       compared_first="2007-05-31", compared_through="2007-06-04", source="issuer",
                       flags=[dict(date="2007-06-04", reason="dividend_mismatch")]))
    return dict(through="2007-06-04", window_first="2007-05-30", window_last="2007-06-04",
                evidence_sha256=None, inventory="c" * 64, observed_at_utc="2007-06-04T22:01:00Z",
                files={"SPY_raw.csv": "a" * 64, "SPY_div.csv": "b" * 64}, funds=funds)


def partial_dashboard(folder):
    return render_history_dashboard(dict(sample_report(folder), inventory=staged_files()))


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            cls.report = sample_report(Path(folder))

    def test_snapshot_is_static_deterministic_and_escapes_text(self):
        report = deepcopy(self.report)
        report["blockers"].append("</li><script>fake()</script>")
        report["current_assessment"]["unused"] = "raw payload"
        before = deepcopy(report)
        page = render_history_dashboard(report)
        self.assertEqual(before, report)
        self.assertEqual(page, render_history_dashboard(report))
        self.assertIn("default-src 'none'", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script", page)
        self.assertNotIn("raw payload", page)
        self.assertIn(report["verified_snapshot"], page)

    def test_all_ten_including_no_history_missing_actions_and_missing_session(self):
        page = render_history_dashboard(self.report)
        for symbol in STARTS:
            self.assertEqual(page.count(f'<details class="fund" id="{symbol}">'), 1)
        self.assertIn('<dt>ETFs present</dt><dd>2 <small>/ 10', page)
        self.assertIn('<dt>Shared returns</dt><dd>0 <small>/ 3', page)
        self.assertIn('<rect x="1" width="1" height="10"/>', page)
        self.assertIn("Internal gap · 2007-05-31", page)
        self.assertIn("Missing price history", page)
        self.assertIn("missing action coverage", page)
        self.assertIn("consistent with price only", page)
        self.assertIn("Gap 75 bp", page)

    def test_independent_and_volume_discrepancies_keep_dates_and_units(self):
        report = deepcopy(self.report)
        fund = report["independent_events"]["funds"]["BIL"]
        fund.update(status="REVIEW", flags=[dict(date="2007-06-04", reason="dividend_mismatch",
                                                 reported="0.75", independent="0.7")])
        report["funds"]["BIL"]["volume"].update(status="REVIEW", flags=[
            dict(date="2007-06-01", reason="volume_unit_mismatch")])
        page = render_history_dashboard(report)
        self.assertIn("Reported 0.75 · Independent 0.7", page)
        self.assertIn("<time>2007-06-01</time><span>volume unit mismatch", page)

    def test_reject_inconsistent_cutoff_or_research_authority(self):
        for change in (dict(through="2007-06-05"), dict(research_authorized=True)):
            with self.assertRaises(ValueError):
                render_history_dashboard(dict(self.report, **change))

    def test_progress_separates_evidence_span_from_outcome_and_partial_checks(self):
        report = deepcopy(self.report)
        events = report["independent_events"]["funds"]["BIL"]
        events.update(evidence=dict(dividends=dict(first="2007-05-31", through="2007-06-04"),
                                    splits=dict(first="2007-06-01", through="2007-06-01")),
                      overlap_returns_checked=1, overlap_first="2007-05-31", overlap_through="2007-06-01")
        page = render_history_dashboard(report)
        row = page.split('id="progress-BIL"')[1].split("</tr>")[0]
        self.assertIn("Cash</span>Full", row)
        self.assertIn("Splits</span>Partial", row)
        self.assertIn("Returns checked</span>1", row)
        self.assertIn("Resolve missing closes", row)
        self.assertIn("Blocked", row)
        self.assertIn("0 of 10 funds passed", page)
        self.assertIn('href="#checks-BIL"', row)
        events["evidence"]["splits"]["through"] = "2007-05-30"
        events["evidence"]["splits"]["first"] = "2007-05-30"
        self.assertIn("Splits</span>Outside", render_history_dashboard(report))

    def test_progress_requires_consistent_fund_outcomes(self):
        report = deepcopy(self.report)
        with self.assertRaisesRegex(ValueError, "fund qualification"):
            render_history_dashboard(dict(report, funds_passing=3))
        report["funds"]["SPY"]["status"] = "PASS"
        report["funds_passing"] = 1
        with self.assertRaisesRegex(ValueError, "fund qualification"):
            render_history_dashboard(report)

    def test_qualification_summary_for_complete_and_failed_volume_cases(self):
        from test_history_qualification import END, independent, paired

        for bad in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                source = paired(home / "prices", bad_volume=bad)
                key, _ = capture(home, "Marilux", [source], END)
                report = qualify(home, key, evidence=independent(home / "evidence"))
            page = render_history_dashboard(report)
            self.assertIn(f"{9 if bad else 10} of 10 funds passed", page)
            self.assertEqual(page.count("Fund checks passed"), 9 if bad else 10)
            self.assertEqual("Verify share units" in page, bad)

    def test_staged_data_cannot_change_qualified_snapshot(self):
        base = render_history_dashboard(self.report)
        staged = render_history_dashboard(dict(self.report, inventory=staged_files()))
        for page in [base, staged]:
            self.assertIn('<dt>ETFs present</dt><dd>2 <small>/ 10', page)
        self.assertIn("Separate Marilux downloads · 2 files", staged)
        self.assertIn("0 of 10 complete pairs", staged)
        self.assertIn("Adjacent return intervals · 0 of 3", staged)
        self.assertIn("First unpaired session · 2007-05-30", staged)
        self.assertIn("Raw only</b> · SPY", staged)
        self.assertIn("No price files</b> · BIL", staged)
        self.assertEqual(base.split('<section class="progress"')[1].split("</section>")[0],
                         staged.split('<section class="progress"')[1].split("</section>")[0])
        self.assertIn("Staged file · SPY_raw.csv", staged)
        self.assertIn("1 fund compared · 1 amount difference", staged)
        self.assertIn("c" * 64, staged)
        self.assertIn("Adjusted</b>Missing", staged)
        self.assertNotIn("Staged file", base)
        self.assertIn("Invalid bar · 2007-06-04", staged)
        self.assertIn("dividend mismatch", staged)
        def section(page):
            return page.split('<section class="funds"')[1].split("</section>")[0]
        self.assertEqual(section(base), section(staged))

    def test_empty_and_flagged_evidence_is_not_a_successful_cash_match(self):
        inventory = staged_files()
        div = inventory["funds"]["SPY"]["dividends"]
        div.update(compared=0, flags=[], different_amount=0, requires_review=True)
        page = render_history_dashboard(dict(self.report, inventory=inventory))
        self.assertIn("Independent evidence requires review", page)
        self.assertIn("No cash dates to compare", page)
        self.assertNotIn("matched exactly", page)
        self.assertNotIn("fund compared", page)
        self.assertIn("0 of 4 usable · 3 missing · 1 invalid", page)
        self.assertIn("1 of 3,613 dates present", page)
        self.assertIn("issuer comparison · 2007-05-31", page)

    def test_dense_findings_retain_all_dates_and_unmatched_cash(self):
        inventory = staged_files()
        div = inventory["funds"]["SPY"]["dividends"]
        div.update(compared=9, missing_provider=1, different_amount=8,
                   flags=[dict(date=f"2007-05-{day}", reason="cash_amount_difference")
                          for day in range(10, 18)] + [dict(date="2007-06-01", reason="missing_provider_cash")])
        page = render_history_dashboard(dict(self.report, inventory=inventory))
        self.assertIn("Inspect all 9 dated findings", page)
        self.assertIn("8 amount differences · 1 unmatched cash date", page)
        self.assertIn("SPY · 2007-06-01 · missing provider cash", page)
        self.assertEqual(page.count("<span>cash amount difference</span>"), 8)

    def test_partial_action_overlap_and_paired_price_fields(self):
        report = deepcopy(self.report)
        report["independent_events"]["funds"]["BIL"].update(
            overlap_returns_checked=1, overlap_first="2007-06-01", overlap_through="2007-06-04")
        report["funds"]["BIL"]["price_flags"] = [
            dict(date="2007-06-04", reason="terminal_anchor_mismatch", fields=["open", "<close>"])]
        page = render_history_dashboard(report)
        self.assertIn("Partial overlap · 1 return checked · 2007-06-01 – 2007-06-04", page)
        self.assertIn("terminal anchor mismatch", page)
        self.assertIn("Affected fields · open, &lt;close&gt;", page)

    def test_refuse_false_pass_and_delivery_from_different_cutoff(self):
        with self.assertRaisesRegex(ValueError, "contradicts"):
            render_history_dashboard(dict(self.report, status="PASS"))
        with self.assertRaisesRegex(ValueError, "cutoffs"):
            render_history_dashboard(dict(self.report, inventory=dict(staged_files(), through="2007-06-05")))

    def test_no_pass_with_contradictory_volume_or_action_checks(self):
        from test_history_qualification import END, independent, paired

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            key, _ = capture(home, "Marilux", [paired(home / "prices")], END)
            original = qualify(home, key, evidence=independent(home / "evidence"))
        for category, change in [("volume", dict(status="UNVERIFIED")), ("volume", dict(sessions_checked=0)),
                                 ("actions", dict(issues=["review"])), ("actions", dict(returns_checked=0)),
                                 ("actions", dict(splits_verified=False))]:
            report = deepcopy(original)
            target = (report["funds"]["BIL"]["volume"] if category == "volume"
                      else report["independent_events"]["funds"]["BIL"])
            target.update(change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "contradicts"):
                render_history_dashboard(report)

    def test_provisional_matches_and_staged_provenance(self):
        inventory = staged_files()
        div = inventory["funds"]["SPY"]["dividends"]
        div.update(matched=1, requires_review=True, flags=[], different_amount=0)
        report = dict(self.report, inventory=inventory)
        page = render_history_dashboard(report)
        self.assertIn("Cash dates matched</b> · 1 of 1 · Provisional matches included · 1", page)
        div.update(compared=2, matched=2, provisional_matches=1)
        self.assertIn("Provisional matches included · 1", render_history_dashboard(report))
        div.update(provisional_matches=3)
        with self.assertRaisesRegex(ValueError, "provisional cash totals"):
            render_history_dashboard(report)
        div.update(compared=1, provisional_matches=1)
        with self.assertRaisesRegex(ValueError, "cash totals"):
            render_history_dashboard(report)
        inventory["evidence_sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "independent evidence"):
            render_history_dashboard(report)

    def test_pre_window_history_does_not_count_as_in_window_coverage(self):
        from test_history_qualification import END, paired

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            source = paired(home / "prices", ["SPY"], days=("2007-05-29",))
            key, _ = capture(home, "Marilux", [source], END)
            report = qualify(home, key)
        self.assertEqual(report["current_assessment"]["funds_present"], 1)
        page = render_history_dashboard(report)
        self.assertIn("<dt>ETFs present</dt><dd>0 <small>/ 10", page)
        self.assertIn("No snapshot closes for SPY", page)

    def test_single_session_and_no_return_window(self):
        with tempfile.TemporaryDirectory() as folder:
            report = sample_report(Path(folder), days=("2007-05-30",))
        page = render_history_dashboard(report)
        self.assertIn("No return intervals in the window", page)
        self.assertIn("Extend the window", page)
        self.assertIn("Splits</span>N/A", page)
        self.assertIn("<dt>Shared returns</dt><dd>0 <small>/ 0", page)
