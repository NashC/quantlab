"""Offline bridge from a selected historian delivery to replayed research inputs."""

import copy
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import test_research_workflow as fixtures
from quantlab import warehouse_pin
from quantlab.archive_comparison import compare, vintage
from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.records import now


class PinTests(unittest.TestCase):
    def setUp(self):
        f = self.fixture = fixtures.WorkflowTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.first = f.reference
        self.choices = dict.fromkeys(f.inputs["symbols"], self.first)
        self.scope = ["--symbols", "SPY", "BIL", "IEF", "--profile", "buy_and_hold",
                      "--start", "2007-05-30", "--through", "2007-05-31"]
        self.screen = dict(schema=1, purpose="historian_reference_screen", research_authorized=False,
                           audit=dict(source_reconciliation="PASS"),
                           funds={s + ".US": dict(snapshot=k, comparisons=[]) for s, k in self.choices.items()})

    def record(self):
        f = self.fixture
        return warehouse_pin.bind(f.home, self.choices, f.inputs["symbols"], f.inputs["start"],
                                  f.inputs["through"], "buy_and_hold")

    def test_cli_passes_pin_into_approved_replay_without_database(self):
        f = self.fixture
        with patch("quantlab.warehouse_pin.subprocess.check_output", return_value=json_bytes(self.screen)):
            record = f.cli("pin", "--warehouse", "fixture", "--market-python", "fixture", *self.scope)
        self.assertEqual(record, self.record())
        self.assertFalse(record["pin"]["research_authorized"])
        path = f.home / "reference.json"
        path.write_bytes(json_bytes(record))
        args = ["--warehouse-pin", path, "--events", f.events, "--snapshot", f.primary, *self.scope]
        assessment = f.cli("check", *args)
        self.assertEqual(assessment["status"], "PASS")
        self.assertEqual(assessment["report"]["inputs"]["warehouse"], record)
        approval = f.home / "approve.json"
        approval.write_bytes(json_bytes(dict(assessment["approval_template"], decision="approve",
                                  recorded_at_utc=now().isoformat(), evidence_and_rights_review="Synthetic")))
        key = f.cli("build", *args, "--approval", approval)["dataset_sha256"]
        path.unlink()
        self.assertEqual(f.cli("verify", key)["report"], assessment["report"])

    def test_unverified_or_revised_screen_is_rejected(self):
        f = self.fixture
        self.screen["funds"]["IEF.US"]["comparisons"].append(dict(raw_changes=1))
        for authorized, reason in ((False, "revisions"), (True, "reconciled")):
            self.screen["research_authorized"] = authorized
            with patch("quantlab.warehouse_pin.subprocess.check_output", return_value=json_bytes(self.screen)), \
                    self.assertRaisesRegex(ValueError, reason):
                warehouse_pin.create(f.home, "unused", "python", f.inputs["symbols"],
                                     f.inputs["start"], f.inputs["through"], "buy_and_hold")

    def test_overlap_checks_payment_dates_missing_events_and_split_revisions(self):
        first, day, last = "2024-01-02", "2024-01-03", "2024-01-04"

        def sample(start, paid, ratio):
            window = dict(first=start, through=last)
            files = {"receipt.json": "receipt", "SPY-div.json": "cash"}
            receipt = dict(completed="2024-01-05T00:00:00Z",
                           files={"SPY-div.json": window, "SPY-splits.json": window})
            cash = [dict(date=d, paymentDate=paid, currency="USD", unadjustedValue="0.1", value="0.1")
                    for d in (first, day) if d >= start] if paid else []
            panel = dict(bars=[dict(date=last, close=5, adjusted_close=5)],
                         splits=[dict(date=last, ratio=ratio)] if ratio else [])
            return vintage(start, "SPY", files, panel, {"receipt": receipt, "cash": cash}.__getitem__)

        original = sample(first, last, "0.5")
        clean = compare(original, sample(day, last, "0.50"))
        self.assertEqual(clean["dividends"]["shared"], 1)
        warehouse_pin._check_changes("SPY", [clean])
        for paid, ratio in ((day, "0.5"), (None, "0.5"), (last, "2"), (last, None)):
            diff = compare(original, sample(day, paid, ratio))
            self.assertEqual(diff["dividends"]["changed_dates"], [day] if paid != last else [])
            self.assertEqual(diff["splits"]["changed_dates"], [last] if ratio != "0.5" else [])
            with self.assertRaisesRegex(ValueError, "dividend or split revisions"):
                warehouse_pin._check_changes("SPY", [diff])

    def test_rehashing_a_changed_scope_or_row_digest_cannot_pass(self):
        f = self.fixture
        record = self.record()
        changed = copy.deepcopy(record)
        changed["pin"]["funds"]["IEF"]["bars_sha256"] = "0" * 64
        changed["pin_sha256"] = digest(json_bytes(changed["pin"]))
        for args in (dict(warehouse=changed), dict(warehouse=record, profile="periodic")):
            with self.assertRaisesRegex(ValueError, "Warehouse pin"):
                f.check(**args)
        self.choices.pop("SPY")
        with self.assertRaisesRegex(ValueError, "per requested"):
            self.record()

    def test_window_flags_block_even_with_a_clean_receipt(self):
        f = self.fixture
        manifest = warehouse_pin.verify(f.home, self.first, current=True)
        flags = manifest["funds"]["SPY"]["validation"]["flags"]
        with patch.object(warehouse_pin, "verify", return_value=manifest):
            flags.append(dict(date="2007-05-29", reason="large_move"))
            self.assertEqual(self.record()["pin"]["blockers"], [])
            flags.append(dict(date="2007-05-31", reason="large_move"))
            self.assertIn("SPY reference validation", self.record()["pin"]["blockers"][0])

    def test_overlapping_deliveries_replay_the_preferred_capture_per_fund(self):
        f = self.fixture
        from test_historical_pilot import HistoricalPilotTests, END
        pilot = HistoricalPilotTests()
        self.addCleanup(pilot.doCleanups)
        pilot.setUp()
        pilot.home = f.home
        pilot.clock += timedelta(minutes=1)
        delivery = pilot.download("repeat", symbols=("SPY",), limit=3)
        second = capture(f.home, "EODHD", [Path(delivery["delivery"])], END)[0]
        self.assertNotEqual(self.first, second)
        refs = [second, self.first]
        with self.assertRaisesRegex(ValueError, "only one capture"):
            f.check(references=refs)
        self.choices["SPY"] = second
        record = self.record()
        result = f.check(references=refs, warehouse=record)
        self.assertEqual(result["reference_by_symbol"], self.choices)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(record["pin"]["comparisons"]["SPY"][0]["other"], self.first)
        changed = copy.deepcopy(record)
        changed["pin"]["selection"]["SPY"] = self.first
        changed["pin_sha256"] = digest(json_bytes(changed["pin"]))
        with self.assertRaisesRegex(ValueError, "preferred"):
            f.check(warehouse=changed)
        with self.assertRaisesRegex(ValueError, "Reference set"):
            f.check(warehouse=record)
