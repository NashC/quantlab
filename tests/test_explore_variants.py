"""Drive the variant store through real synthetic exports, then disconnect the archive."""

from contextlib import closing
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
import unittest
from unittest.mock import patch

import test_explore as fixtures
from quantlab import explore_inputs, explore_variants as variants, historian, world_database, world_handoff, world_quality
from quantlab.codec import digest, json_bytes
from quantlab.records import read_json, record


def request():
    return dict(name="Quarterly check", start="2025-03-31", through="2025-04-02",
                portfolio=dict(weights={"QQQ": "80.0", "BIL": "20"}, frequency="quarterly"),
                benchmark=dict(weights={"QQQ": "100"}, frequency="buy_and_hold"),
                starting_cash_usd="10000", fee_bp="5")


class VariantTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.ExplorationTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.root = self.fx.root / "p17"
        self.source = dict(database=self.fx.database, quality=self.fx.quality)
        self.lineage = self.enterContext(patch.object(variants, "_provenance", return_value={"commit": "one"}))

    def test_two_leg_costs_against_hand_calculated_drifting_portfolio(self):
        # $10,100 buys $10,000 after the 1% entry charge. By quarter end + 1,
        # QQQ and BIL mark to $6,000 and $5,000. Selling $505 and buying $495
        # costs $10. Each sleeve then holds $5,495 before returns of -25% and +10%.
        moving = fixtures.ExplorationTests()
        self.addCleanup(moving.doCleanups)
        moving.setUp(closes={"QQQ": [10, 12, 9], "BIL": [10, 10, 11]})
        settings = request() | dict(starting_cash_usd="10100", fee_bp="100")
        settings["portfolio"]["weights"] = {"QQQ": "50", "BIL": "50"}
        report = variants.run(self.root, settings, database=moving.database, quality=moving.quality)
        result = report["result"]
        reset = result["ledgers"]["portfolio"][1]
        self.assertEqual(Decimal(reset["traded_usd"]), 1000)
        self.assertEqual(Decimal(reset["cost_usd"]), 10)
        self.assertEqual(Decimal(reset["wealth_usd"]), 10990)
        self.assertEqual(Decimal(result["summary"]["portfolio"]["ending_wealth_usd"]), Decimal("10165.75"))
        self.assertEqual(Decimal(result["summary"]["portfolio"]["cost_usd"]), 110)
        self.assertEqual(Decimal(result["summary"]["benchmark"]["ending_wealth_usd"]), 9000)
        self.assertEqual(Decimal(result["summary"]["benchmark"]["max_drawdown"]), Decimal("0.25"))
        self.assertEqual(variants.reopen(self.root, variants.identifier(report)), report)

    def test_loaded_revision_and_request_must_agree_before_publication(self):
        with self.assertRaisesRegex(ValueError, "Restart"):
            variants.run(self.root, request(), expected_provenance={"commit": "stale"}, **self.source)
        self.lineage.side_effect = [{"commit": "one"}, {"commit": "two"}]
        with self.assertRaisesRegex(ValueError, "during this run"):
            variants.run(self.root, request(), **self.source)
        self.assertEqual(variants.saved(self.root), [])

    def test_distinct_schedules_costs_and_exact_replay_after_archive_replacement(self):
        self.assertEqual(variants.saved(self.root), [])
        first = variants.run(self.root, request(), **self.source)
        self.assertEqual(first["state"], "EXPLORATORY")
        self.assertFalse(first["research_authorized"])
        self.assertEqual(first["config"]["portfolios"]["portfolio"]["weights"], {"QQQ": "0.8", "BIL": "0.2"})
        ledger = first["result"]["ledgers"]
        self.assertEqual(ledger["benchmark"][1]["action"], "hold")
        self.assertEqual(ledger["portfolio"][1]["action"], "rebalance")
        self.assertEqual(float(ledger["benchmark"][0]["sleeves"]["BIL"]["weight"]), 0)
        first_id = variants.identifier(first)
        second = request()
        second.update(name="Annual", fee_bp="0", starting_cash_usd="5000")
        second["portfolio"]["frequency"] = "annual"
        second["benchmark"]["frequency"] = "monthly"
        alternate = variants.run(self.root, second, expected_checkpoint=first["checkpoint"], **self.source)
        self.assertEqual(float(alternate["result"]["summary"]["portfolio"]["ending_wealth_usd"]), 5000)
        self.assertEqual(alternate["result"]["ledgers"]["portfolio"][1]["action"], "hold")
        self.assertEqual(alternate["result"]["ledgers"]["benchmark"][1]["action"], "rebalance")
        self.assertIsNone(alternate["result"]["summary"]["portfolio"]["drawdown"])
        self.assertEqual(variants.run(self.root, second, **self.source), alternate)
        self.assertEqual([s["name"] for s in variants.saved(self.root)], ["Annual", "Quarterly check"])
        self.assertEqual(len(list((self.root / "pins").iterdir())), 1)
        self.fx.database.rename(self.fx.root / "prior.duckdb")
        self.fx.database.write_bytes(b"new archive")
        self.fx.quality.unlink()
        self.lineage.side_effect = AssertionError("Current revision must not replace creator")
        self.assertEqual(variants.reopen(self.root, first_id), first)
        self.assertEqual(variants.reopen(self.root, variants.identifier(alternate)), alternate)

    def test_fixed_example_reproduces_both_original_ledgers_and_summaries(self):
        settings = request()
        settings["benchmark"]["weights"] = dict(settings["portfolio"]["weights"])
        report = variants.run(self.root, settings, **self.source)
        settings["portfolio"]["weights"]["BIL"] = "10"
        self.assertEqual(report["variant"]["portfolio"]["weights"]["BIL"], "20")
        pin = self.root / "pins" / report["bundle_sha256"]
        original = self.fx.root / "fixed.json"
        with patch("quantlab.explore._provenance", return_value={"commit": "example"}):
            self.fx.invoke("run", "--bundle", pin, *self.fx.window, "--out", original)
        expected = read_json(original)["result"]
        for before, after in [("hold", "benchmark"), ("reset", "portfolio")]:
            for key in ("ledgers", "summary"):
                self.assertEqual(report["result"][key][after], expected[key][before])

    def test_pinned_subset_ignores_unselected_gap_and_keeps_original_bytes(self):
        bundle = explore_inputs.pin(self.fx.database, self.fx.quality, self.fx.root,
                                    addresses=["US:GAP", "US:QQQ", "US:BIL"])
        first = variants.run(self.root, request(), bundle=bundle)
        self.assertEqual(set(first["instruments"]), {"US:QQQ", "US:BIL"})
        config = request()
        config["benchmark"]["weights"] = {"GAP": "100"}
        with patch.object(variants.research_engine, "simulate", side_effect=AssertionError("blocked")):
            blocked = variants.run(self.root, config, bundle=bundle)
            self.assertEqual(blocked["state"], "BLOCKED")
            self.assertNotIn("result", blocked)
            self.assertEqual(blocked["instruments"]["US:GAP"]["missing_sessions"], ["2025-04-01"])
            self.assertEqual(variants.reopen(self.root, variants.identifier(blocked)), blocked)
        config["benchmark"]["weights"] = {"OTHER": "100"}
        with self.assertRaisesRegex(ValueError, "Outside this pinned dataset"):
            variants.run(self.root, config, bundle=bundle)
        bundle.rename(self.fx.root / "offline")
        self.assertEqual(variants.reopen(self.root, variants.identifier(first)), first)

    def test_d5_replay_needs_no_external_source_but_every_saved_byte(self):
        folder = self.fx.root / "handoff"
        self.fx.source.chmod(0o600)
        pin = world_handoff.pin(self.fx.source, self.fx.database, ["US:QQQ", "US:BIL"], folder)
        with self.assertRaisesRegex(ValueError, "identity"):
            variants.run(self.root, request(), bundle=folder, handoff_sha256="f"*64)
        first = variants.run(self.root, request(), bundle=folder, handoff_sha256=pin)
        folder.rename(self.fx.root / "offline")
        self.assertEqual(first["input_format"], "d5_handoff")
        key = variants.identifier(first)
        self.assertEqual(variants.reopen(self.root, key), first)
        for name in ("cleaned-dataset.json", "batch-quality.json.gz", "manifest.json"):
            path = self.root / "pins" / pin / name
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            raw = path.read_bytes()
            path.write_bytes(raw + b" ")
            with self.assertRaises(ValueError):
                variants.reopen(self.root, key)
            path.write_bytes(raw)

    def test_reject_resealed_warnings_settings_and_accounting(self):
        first = variants.run(self.root, request(), **self.source)
        for field in ("warnings", "fees", "ledger", "approval", "reference"):
            receipt = deepcopy(first)
            if field == "warnings":
                receipt["instruments"]["US:BIL"]["warnings"] = []
            elif field == "fees":
                receipt["config"]["fee_bp"] = "2"
            elif field == "ledger":
                result = receipt["result"]
                ledger = result["ledgers"]["benchmark"]
                ledger[0]["cost_usd"] = "0"
                result["summary"]["benchmark"]["ledger_sha256"] = digest(json_bytes(ledger))
                receipt["result_sha256"] = digest(json_bytes(result))
            elif field == "approval":
                receipt["research_authorized"] = True
            else:
                receipt["bundle_sha256"] = "../outside"
            key = variants.identifier(receipt)
            record(self.root / "runs" / (key + ".json"), receipt)
            with self.assertRaises(ValueError):
                variants.reopen(self.root, key)

    def test_wrong_pin_changed_or_untrusted_receipts_do_not_display(self):
        first = variants.run(self.root, request(), **self.source)
        key = variants.identifier(first)
        path = self.root / "runs" / (key + ".json")
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "checksum"):
            variants.reopen(self.root, key)
        with self.assertRaisesRegex(ValueError, "changed"):
            variants.run(self.root, request(), **self.source)
        self.assertEqual(variants.saved(self.root), [])
        for invalid in ("../../test", "F"*64, None):
            with self.assertRaisesRegex(ValueError, "identifier"):
                variants.reopen(self.root, invalid)
        folder = self.root / "runs"
        folder.rename(self.root / "elsewhere")
        folder.symlink_to(self.root / "elsewhere", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "private directory"):
            variants.reopen(self.root, key)

    def test_archive_advance_rejects_stale_selector_and_preserves_original_run(self):
        first = variants.run(self.root, request(), **self.source)
        initial = first["checkpoint"]
        # Add the fixture's missing PART splits endpoint, advance the projection and publish its new QA.
        clock = datetime.fromisoformat("2025-12-31T01:00:00+00:00")
        with patch.object(historian, "now", return_value=clock):
            with closing(historian.connection(self.fx.source, create=True)) as archive:
                stamp = "2025-12-30T01:00:00+00:00"
                job, raw = "splits US PART", json_bytes([])
                historian.save(archive, job, dict(job=job, status="ok", sha256=digest(raw),
                                                   reserved=stamp, received=stamp), raw)
            world_database.refresh(self.fx.source, self.fx.database)
            proof = world_database.refresh(self.fx.source, self.fx.database, verify=True)
            report, index = world_quality.build(self.fx.database, self.fx.source, proof=proof)
            self.source["quality"] = self.fx.root / "later-quality.json.gz"
            world_quality.write_snapshot(self.source["quality"], report, index)
        with patch.object(variants.research_engine, "simulate") as sim, self.assertRaisesRegex(
                ValueError, "Archive changed"):
            variants.run(self.root, request(), expected_checkpoint=initial, **self.source)
        sim.assert_not_called()
        self.assertEqual(len(list((self.root / "pins").iterdir())), 1)
        self.assertEqual(len(variants.saved(self.root)), 1)
        newer = variants.run(self.root, request(), **self.source)
        self.assertEqual(newer["checkpoint"]["responses"], initial["responses"] + 1)
        self.assertNotEqual(newer["bundle_sha256"], first["bundle_sha256"])
        self.assertEqual(variants.reopen(self.root, variants.identifier(first)), first)

    def test_invalid_requests_stop_before_reading_sources(self):
        with patch.object(explore_inputs, "pin") as pin:
            for changes in (dict(name=" "), dict(name="bad\nname"), dict(fee_bp="-5"), dict(fee_bp=1),
                            dict(starting_cash_usd="0"), dict(start="2025-03-30"), dict(start="20250401"),
                            dict(start="2025-04-02"), dict(through="9999-12-31"), dict(approved=True)):
                with self.assertRaises(ValueError, msg=changes):
                    variants.run(self.root, request() | changes, **self.source)
            for weights in ({"A": "100", "UNUSED": "0"}, {"A": "99.99999999"}, {"A": "100", "B": ".00000001"}, {"A": "NaN"},
                            {"A": 100}, {"A": "1E2"}, {"../A": "100"}, {"A": "100.000000001"},
                            {"A": "110", "B": "-10"}, {"A": "100", **{str(i): "0" for i in range(12)}}):
                req = request()
                req["benchmark"]["weights"] = weights
                with self.assertRaises(ValueError, msg=weights):
                    variants.run(self.root, req, **self.source)
            pin.assert_not_called()
