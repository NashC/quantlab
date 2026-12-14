"""Offline reporting keeps delivery, source and study decisions distinct."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quantlab.codec import digest, json_bytes
from quantlab.dashboard import operations as page
from quantlab.study_registration import FIRST, LAST, SYMBOLS
from test_command_center import fixture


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
        d.update(pi_export_matched=True, launch_comparison_verified=False,
                 status=dict(start="2024-01-13", verified=0, latest=None, ok=True, review={},
                             status="WAITING", expected=None,
                             failed=[], missed=[], incomplete=[]),
                 weekly=[dict(vintage="2024-01-06", receipt="7"*64, completed="2024-01-06T23:00:00Z")],
                 continuity=dict(previous_as_of="2024-01-13T08:00:00Z", previous_sha256="1"*64,
                                 retained=dict(weekly=1, daily=0, supplements=0)),
                 launch_sessions=[dict(session=day, primary="waiting", receipt=None, previous=None,
                                       compared_changes=None, supplement="inactive", symbol=None,
                                       supplement_receipt=None) for day in ("2024-01-16", "2024-01-17")])
        d["commissioning"]["waiting_for"].append("revision_comparison")
        d.update(manifest="2"*64, snapshot="3"*64, export_sha256="4"*64, comparison_sha256="5"*64)
        return d

    def test_live_observation_needs_fingerprints_and_consistent_receipt_counts(self):
        d = self._live()
        with self.assertRaisesRegex(ValueError, "fingerprints"):
            page._check_delivery(dict(d, manifest=""))
        page._check_delivery(d)
        d["continuity"]["retained"]["weekly"] = 0
        with self.assertRaisesRegex(ValueError, "continuity"):
            page._check_delivery(d)
        d["status"]["review"]["2024-01-16"] = ["BIL"]
        with self.assertRaisesRegex(ValueError, "review dates"):
            page._check_delivery(d)

    def test_weekly_inventory_and_pending_checks_are_reconciled(self):
        d = self._live()
        row = d["weekly"][0]
        for change in (dict(receipt=""), dict(completed="2024-01-15T12:00:00Z")):
            with self.subTest(change=change), patch.dict(row, change), self.assertRaisesRegex(ValueError, "weekly"):
                page._check_delivery(d)
        with self.subTest(duplicate=True), self.assertRaisesRegex(ValueError, "weekly"):
            page._check_delivery(dict(d, weekly=[row, row]))
        with patch.dict(d["commissioning"], waiting_for=["first_scheduled_delivery"]):
            with self.subTest(waiting=True), self.assertRaisesRegex(ValueError, "Waiting list"):
                page._check_delivery(d)
        page._check_delivery(dict(d, as_of="2024-01-16T23:34:59Z"))
        with self.assertRaisesRegex(ValueError, "scheduled receipts"):
            page._check_delivery(dict(d, as_of="2024-01-16T23:35:00Z"))

    def test_verified_delivery_cannot_hide_primary_or_supplemental_flags(self):
        d = self._live()
        first, second = (r["session"] for r in d["launch_sessions"])
        d.update(as_of=second + "T23:55:00Z", first_delivery_verified=True,
                 launch_comparison_verified=True, revisions_verified=True)
        actions = dict(start=first, completed={}, review={}, failed=[], missed=[])
        d["status"].update(status="CLEAR", expected=second, latest=second, verified=2, actions=actions)
        d["commissioning"].update(status="VERIFIED", waiting_for=[])
        for n, (point, symbol) in enumerate(zip(d["launch_sessions"], ("IEF", "QQQ"))):
            day = point["session"]
            prior = first if n else None
            receipt, extra = str(n)*64, str(n+8)*64
            d["daily"].append(dict(vintage=day, flags=[], receipt=receipt, previous=prior,
                                   completed=day+"T23:16:00Z", compared=14*n, changed_fields=0, symbols=10))
            d["supplements"].append(dict(vintage=day, flags=[], receipt=extra, previous=None,
                                         completed=day+"T23:40:00Z", compared=0, changed_fields=0,
                                         symbol=symbol, daily_receipt_sha256=receipt))
            actions["completed"][day] = symbol
            point.update(primary="verified", receipt=receipt, previous=prior, compared_changes=0 if n else None,
                         supplement="verified", symbol=symbol, supplement_receipt=extra)
        page._check_delivery(d)
        with self.subTest(status="MISSED"), patch.dict(d["status"], status="MISSED"):
            with self.assertRaisesRegex(ValueError, "Daily status"):
                page._check_delivery(d)
        for source, status, field, flag in (
                ("daily", d["status"], "primary_review_dates", "SPY-eod.json"),
                ("supplements", actions, "action_review_dates", "IEF-div.json")):
            d[source][0]["flags"] = [flag]
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "Review flags"):
                page._check_delivery(d)
            status["review"][first] = [flag]
            d["commissioning"][field] = [first]
            page._check_delivery(d)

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
