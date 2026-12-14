"""Offline reporting keeps delivery, source and study decisions distinct."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quantlab import study_evidence
from quantlab.delivery import delivery_checks
from quantlab.dashboard.command_center import _operations
from quantlab.codec import digest, json_bytes
from quantlab.dashboard import operations as page
from quantlab.study_registration import FIRST, LAST, SYMBOLS
from test_command_center import completed_delivery, fixture


def sample():
    delivery = fixture()["operations"]
    funds = {s: dict(status="BLOCKED", gaps=[], issues=["unverified <source>"], flags=[],
                     actions=["Review"], uncovered_sessions=dict(splits=20), volume="UNVERIFIED")
             for s in SYMBOLS}
    study = dict(pins=dict(evidence="a" * 64), checks=dict(qualification="Blocked"), funds=funds,
                 expected_returns=19, issues=["<img src=x>"], action="Review events")
    screen = dict(funds={"IEF.US": dict(status="BLOCKED", blockers=["Review"], warnings=[],
                                        snapshot="3" * 64, gap_ranges=[dict(sessions=2)],
                                        flags=[], first=FIRST, through=LAST, bars=19)})
    raw = dict(compared=20, different=1, worst=dict(gap_bp="-10", date=LAST))
    review = dict(inputs=dict(warehouse=dict(pin_sha256="b" * 64)), sessions=20,
                  funds={s: dict(retrieval=None) for s in SYMBOLS}, status="BLOCKED",
                  evidence={"evidence.json": "a" * 64}, blockers=[], warnings=[],
                  sensitivity=dict(SPY=dict(raw=None), IEF=dict(raw=raw),
                                   BIL=dict(raw=dict(compared=17, different=0, worst={}))))
    return screen, review, study, delivery


class OperationsTests(unittest.TestCase):
    def test_zip_identity_and_scope_must_match_before_using_actions(self):
        files = {"raw.zip": "1" * 64, "adj.zip": "2" * 64}
        manifest = dict(provider="Marilux", through=LAST,
                        sources=[dict(symbols=SYMBOLS, files={**files, "bundle.toml": "3" * 64})])
        inventory = dict(through=LAST, files=files)
        page._match_pair(manifest, inventory)
        for bad in (dict(inventory, through=FIRST), dict(inventory, files={"raw.zip": "1" * 64}),
                    dict(inventory, files={"raw.zip": "1" * 64, "adj.zip": "4" * 64})):
            with self.assertRaises(ValueError):
                page._match_pair(manifest, bad)
        with self.assertRaises(ValueError):
            page.collect(None, None, None, None, None, None, paired_inventory="x")

    def test_partial_and_unavailable_are_distinct_from_live_or_complete(self):
        html = page.render(*sample(), "0" * 64)
        for text in ("Comparison unavailable", "Partial comparison", "2 missing fund sessions",
                     "Local restore only", "Snapshot qualification · Blocked", "&lt;img src=x&gt;",
                     "No staged dividend comparison", "-10.0000 bp"):
            self.assertIn(text, html)
        for text in ("<img", "<script", "Pi matched restore"):
            self.assertNotIn(text, html)

    def test_missing_cash_is_explicit(self):
        finding = dict(staged=None, issuer="0.33", supports_omitted_adjustment=True)
        item = dict(cash_findings={"2007-09-04": finding}, issuer_cash_excluded=["2007-09-04"],
                    reconstruction=dict(staged_omitting_absent=dict(outside=0)), inconsistent_blocks=[])
        actions = dict(paired_inventory="1" * 64, dividend_inventory="2" * 64,
                       funds={s: item for s in SYMBOLS})
        html = page.render(*sample(), "0" * 64, actions)
        self.assertIn("2007-09-04 · Dividend absent", html)
        self.assertEqual(html.count("Adjustment findings (1)"), 3)
        self.assertIn("Prices support an omitted adjustment", html)
        item["reconstruction"]["staged_omitting_absent"]["outside"] = 21
        self.assertIn("21 adjusted closes outside", page.render(*sample(), "0" * 64, actions))

    def test_capture_notes_bind_settings_original_bytes_and_inventory(self):
        files = {"raw.zip": b"raw", "adj.zip": b"adj"}
        bundle = dict(raw_file="raw.zip", adjusted_file="adj.zip", source_url="source",
                      terms_reference="terms reviewed 2026-12-13", settings={"session": "regular"})
        entries = {k: dict(marilux_origin_checked=True, sha256=digest(v), bytes=len(v)) for k,v in files.items()}
        notes = dict(inventory="i", terms="terms", terms_reviewed_on="2026-12-13",
                     source_page="source", observed_settings=bundle["settings"], delivery=entries)
        page._check_notes(notes, "i", bundle, files)
        for bad in (dict(notes, inventory="wrong"), dict(notes, observed_settings={}),
                    dict(notes, delivery={**entries, "raw.zip": dict(entries["raw.zip"], bytes=4)})):
            with self.assertRaises(ValueError):
                page._check_notes(bad, "i", bundle, files)
        with self.assertRaises(ValueError):
            page._check_notes(notes, "i", bundle, {**files, "adj.zip": b"bad"})

    def _live(self):
        d = sample()[-1]
        d["commissioning"]["scope"] = "live"
        d.update(pi_export_matched=True,
                 weekly=[dict(vintage="2024-01-06", receipt="7"*64, completed="2024-01-06T23:00:00Z")],
                 continuity=dict(previous_as_of="2024-01-13T08:00:00Z", previous_sha256="1"*64,
                                 retained=dict(weekly=1, daily=0, supplements=0)))
        return d

    def test_live_observation_needs_fingerprints_and_consistent_receipt_counts(self):
        d = self._live()
        with self.assertRaisesRegex(ValueError, "fingerprints"):
            delivery_checks(dict(d, manifest=""))
        delivery_checks(d)
        d["continuity"]["retained"]["weekly"] = 0
        with self.assertRaisesRegex(ValueError, "continuity"):
            delivery_checks(d)
        d["status"]["review"]["2024-01-16"] = ["BIL"]
        with self.assertRaisesRegex(ValueError, "review dates"):
            delivery_checks(d)

    def test_weekly_inventory_and_pending_checks_are_reconciled(self):
        d = self._live()
        row = d["weekly"][0]
        for change in (dict(receipt=""), dict(completed="2024-01-15T12:00:00Z")):
            with self.subTest(change=change), patch.dict(row, change), self.assertRaisesRegex(ValueError, "weekly"):
                delivery_checks(d)
        with self.subTest(duplicate=True), self.assertRaisesRegex(ValueError, "weekly"):
            delivery_checks(dict(d, weekly=[row, row]))
        with patch.dict(d["commissioning"], waiting_for=["first_scheduled_delivery"]):
            with self.subTest(waiting=True), self.assertRaisesRegex(ValueError, "Waiting list"):
                delivery_checks(d)
        delivery_checks(dict(d, as_of="2024-01-16T23:34:59Z"))
        with self.assertRaisesRegex(ValueError, "scheduled receipts"):
            delivery_checks(dict(d, as_of="2024-01-16T23:35:00Z"))

    def test_verified_delivery_cannot_hide_primary_or_supplemental_flags(self):
        d = completed_delivery()
        first = d["first_scheduled_session"]
        actions = d["status"]["actions"]
        delivery_checks(d)
        with self.subTest(status="MISSED"), patch.dict(d["status"], status="MISSED"):
            with self.assertRaisesRegex(ValueError, "Daily status"):
                delivery_checks(d)
        for source, status, field, flag in (
                ("daily", d["status"], "primary_review_dates", "SPY-eod.json"),
                ("supplements", actions, "action_review_dates", "IEF-div.json")):
            d[source][0]["flags"] = [flag]
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "Review flags"):
                delivery_checks(d)
            status["review"][first] = [flag]
            d["commissioning"][field] = [first]
            delivery_checks(d)

    def test_reconcile_delivery_across_all_consumers(self):
        report = completed_delivery()
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "delivery.json"
        path.write_bytes(json_bytes(report))
        self.assertEqual(study_evidence._delivery(path)["status"], "VERIFIED")
        self.assertIn("Verified", _operations(report))
        # A summary and the underlying receipt can both name an impossible symbol.
        first = report["daily"][0]["vintage"]
        report["supplements"][0]["symbol"] = report["launch_sessions"][0]["symbol"] = "GLD"
        report["status"]["actions"]["completed"][first] = "GLD"
        path.write_bytes(json_bytes(report))
        for consume in (delivery_checks, _operations, lambda _: study_evidence._delivery(path)):
            with self.subTest(consumer=consume), self.assertRaises(ValueError):
                consume(report)

    def test_action_plan_flags_and_quota_must_agree_with_primary_receipt(self):
        d = completed_delivery()
        primary, extra = d["daily"][0], d["supplements"][0]
        actions = d["status"]["actions"]
        for target, changes in (
                (actions, dict(next_symbol="IEF")), (actions, dict(start="2024-01-12")),
                (primary, dict(attempts=13)), (primary, dict(utc_day_charged=15)),
                (primary, dict(retries=False)), (extra, dict(attempts=3, retries=1)),
                (extra, dict(other_utc_day_charges=1)), (extra, dict(primary_and_supplement_attempts=15)),
                (d["pages"], {"health.html": 1}), (d, dict(coverage="UNKNOWN"))):
            with self.subTest(change=changes), patch.dict(target, changes), self.assertRaises(ValueError):
                delivery_checks(d)
        primary.update(attempts=15, retries=1, utc_day_charged=21)
        extra.update(primary_and_supplement_attempts=17, other_utc_day_charges=4)
        delivery_checks(d)
        # The rotating price is copied from the primary receipt, including its revision flag.
        day = primary["vintage"]
        actions["review"][day] = extra["flags"] = ["QQQ-div.json"]
        d["commissioning"]["action_review_dates"] = [day]
        with self.assertRaises(ValueError):
            delivery_checks(d)
        actions["review"][day] = extra["flags"] = ["IEF-eod.json"]
        with self.assertRaises(ValueError):
            delivery_checks(d)
        d["status"]["review"][day] = primary["flags"] = ["IEF-eod.json"]
        d["commissioning"]["primary_review_dates"] = [day]
        delivery_checks(d)

    def test_wrong_week_duplicate_receipt_and_false_failure_labels_stop_publication(self):
        d = self._live()
        for week in ("2024-01-05", "2024-01-13", "2024-01-20"):
            with self.subTest(week=week), patch.dict(d["weekly"][0], vintage=week), self.assertRaises(ValueError):
                delivery_checks(d)
        d["monitor_ok"] = False
        d["commissioning"].update(status="ATTENTION", problems=["coverage"])
        with self.assertRaises(ValueError):
            delivery_checks(d)
        d["commissioning"]["problems"] = ["monitor"]
        delivery_checks(d)
        d = completed_delivery()
        duplicate = d["daily"][0]["receipt"]
        d["supplements"][1]["receipt"] = d["launch_sessions"][1]["supplement_receipt"] = duplicate
        with self.assertRaises(ValueError):
            delivery_checks(d)

    def test_incomplete_delivery_cannot_fall_back_to_verified(self):
        d = completed_delivery()
        del d["launch_sessions"], d["launch_comparison_verified"]
        with self.assertRaises(ValueError):
            _operations(d)

    def test_inconsistent_delivery_cannot_be_presented_as_success(self):
        screen, review, study, delivery = sample()
        delivery["commissioning"]["status"] = "VERIFIED"
        with self.assertRaisesRegex(ValueError, "commissioning"):
            page.render(screen, review, study, delivery, "0" * 64)

    def test_evidence_change_and_future_report_stop_generation(self):
        screen, review, study, delivery = sample()
        pin = dict(pin=dict(selection=dict.fromkeys(SYMBOLS, "e" * 64)))
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(page.warehouse_pin, "screen_and_pin", return_value=(screen, pin)),
              patch.object(page.research_dataset, "assemble", return_value=(review, {}, {})),
              patch.object(page.readiness, "assess_treasury", return_value=study)):
            report = Path(tmp) / "delivery.json"
            delivery["as_of"] = "2099-01-01T00:00:00Z"
            report.write_bytes(json_bytes(delivery))
            with self.assertRaisesRegex(ValueError, "future"):
                page.collect(None, None, None, None, None, report)
            study["pins"]["evidence"] = "c" * 64
            with self.assertRaisesRegex(ValueError, "different evidence"):
                page.collect(None, None, None, None, None, report)
