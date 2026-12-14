"""Offline reporting keeps delivery, source and study decisions distinct."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quantlab.codec import json_bytes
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
        item = dict(staged_missing=["2007-09-04"], issuer_cash_excluded=["2007-09-04"], inconsistent_blocks=[])
        actions = dict(paired_inventory="1" * 64, dividend_inventory="2" * 64,
                       funds={s: item for s in SYMBOLS})
        html = page.render(*sample(), "0" * 64, actions)
        self.assertIn("2007-09-04 · Dividend absent", html)
        self.assertIn("2007-09-04 · Adjustments exclude issuer cash", html)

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
