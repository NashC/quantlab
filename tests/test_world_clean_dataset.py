import json
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import duckdb

from quantlab import historian, world_clean_dataset as clean, world_database, world_quality, world_trade_dates as dates
from quantlab.codec import digest, json_bytes
from quantlab.records import record


class CleanDatasetTests(unittest.TestCase):
    def setUp(self):
        temp = Path(self.enterContext(TemporaryDirectory()))
        self.source, self.database, self.artifact = temp / "2026-01-01.sqlite", temp / "clean.duckdb", temp / "clean.json"
        archive = historian.connection(self.source, create=True)
        self.addCleanup(archive.close)
        self.enterContext(patch.object(world_database, "room"))
        self.enterContext(patch.object(historian, "capacity", return_value={"restore_bytes": 0}))
        self.enterContext(patch.object(dates, "VINTAGE", self.source.stem))
        def save(job, payload):
            content = json.dumps(payload).encode()
            seq, = archive.execute("SELECT count(*) FROM responses").fetchone()
            stamp = f"2026-01-01T00:00:{seq:02}+00:00"
            with patch.object(historian, "now", return_value=datetime.fromisoformat(stamp)+timedelta(seconds=1)):
                historian.save(archive, job, dict(status="ok", job=job, sha256=historian.digest(content),
                                                   reserved=stamp, received=stamp), content)

        save("exchanges", [dict(Code="US"), dict(Code="TO")])
        listing = dict(Name="Mock Fund", Exchange="NASDAQ", Currency="USD", Type="ETF")
        save("delisted US", [dict(listing, Code=code) for code in ("MOCK", "ZERO", "BAD")])
        save("active TO", [dict(Code="XIU", Name="Control Fund", Exchange="TO", Currency="CAD", Type="ETF",
                                    Isin="CA46428D1087")])
        for address, unit in (("US MOCK", "USD"), ("TO XIU", "CAD")):
            bars = [dict(date=f"2025-12-{day}", open=10, high=10, low=10, close=10, adjusted_close=10, volume=100)
                    for day in (15, 16, 17, 18)]
            save(f"eod {address}", bars)
            save(f"div {address}", [dict(date="2025-12-15", currency=unit, unadjustedValue="0.10")])
            save(f"splits {address}", [dict(date="2025-12-17", split="2/1")])
        bars = [dict(date=f"2025-12-{day}", open=10, high=10, low=10, close=10, adjusted_close=10, volume=0)
                for day in (15, 17)]
        missing = dict(dict.fromkeys(("open", "high", "low", "close", "adjusted_close", "volume"), 0),
                       date="2025-12-16")
        save("eod US ZERO", [bars[0], missing, bars[1]])
        save("eod US BAD", [bars[0], missing, dict(bars[1], volume=-1)])
        for code in ("ZERO", "BAD"):
            save(f"div US {code}", [dict(date="2025-12-16", currency="USD", unadjustedValue="0.10")])
            save(f"splits US {code}", [dict(date="2025-12-16", split="2/1")])
        with patch.object(historian, "now", return_value=datetime.fromisoformat("2026-01-02T00:00:00+00:00")):
            world_database.refresh(self.source, self.database)
            proof = world_database.refresh(self.source, self.database, verify=True)
            self.quality, _ = world_quality.build(self.database, self.source, proof=proof)
        with duckdb.connect(str(self.database), read_only=True) as db:
            reviewed = world_quality.rows(db, dates.PRICE_ROWS, ["MOCK"])
        rule = dates.TradingDates("MOCK", "Mock Fund", None, date(2025, 12, 16), date(2025, 12, 17),
                                  ("https://example.com/dates",))
        self.enterContext(patch.object(dates, "BATCH_RULES", (rule,)))
        self.enterContext(patch.object(dates, "BATCH_INPUTS", {"MOCK": ("NASDAQ", digest(json_bytes(reviewed)))}))

    def test_derives_only_reviewed_rows_and_replays_exact_bundle(self):
        addresses = ["US:MOCK", "TO:XIU"]
        artifact = clean.build(self.database, self.quality, addresses)
        self.assertEqual(artifact, clean.build(self.database, self.quality, reversed(addresses)))
        control, fund = artifact["body"]["histories"]
        self.assertEqual(control["cleanup"], "no_reviewed_rule")
        self.assertEqual(control["listing"]["currency"], "CAD")
        self.assertEqual(control["listing"]["observed_at"], "2026-01-01T00:00:02+00:00")
        self.assertEqual(len(control["prices"]), 4)
        self.assertFalse(control["exclusions"])
        self.assertIsNone(control["trading_dates"])
        self.assertEqual(control["venue_calendar"]["state"], "screened")
        self.assertEqual(control["venue_calendar"]["expected_sessions"], 4)
        self.assertEqual(fund["cleanup"], "reviewed_trading_dates")
        self.assertEqual([str(row["session"]) for row in fund["prices"]], ["2025-12-16", "2025-12-17"])
        self.assertEqual([entry["reason"] for entry in fund["exclusions"]], ["before_first_trade", "after_last_trade"])
        for entry in fund["exclusions"]:
            self.assertEqual(entry["expected_sha256"], digest(json_bytes(entry["original"])))
        self.assertEqual(artifact["body"]["trading_date_rule_version"], dates.RULE_VERSION)
        self.assertEqual(artifact["body"]["adjusted_close_convention"], "source_as_delivered")
        self.assertTrue(control["source_findings"])
        self.assertFalse(artifact["body"]["research_authorized"])

        original = clean.build(self.database, self.quality, addresses, apply_rules=False)
        _, original_fund = original["body"]["histories"]
        self.assertEqual(fund["source_prices_sha256"], digest(json_bytes(original_fund["prices"])))
        self.assertEqual(fund["distributions"], original_fund["distributions"])
        self.assertEqual(fund["splits"], original_fund["splits"])
        self.assertEqual(fund["source_findings"], original_fund["source_findings"])
        record(self.artifact, artifact)
        self.assertEqual(artifact, clean.replay(self.database, self.quality, self.artifact))

    def test_exact_zero_exclusion_leaves_session_missing_and_preserves_actions(self):
        artifact = clean.build(self.database, self.quality, ["US:ZERO"])
        cleaned, = artifact["body"]["histories"]
        self.assertEqual(cleaned["cleanup"], "all_zero_price_bars")
        self.assertEqual(cleaned["missing_zero_bar_sessions"], [date(2025, 12, 16)])
        self.assertEqual(cleaned["counts"]["excluded_all_zero_price_rows"], 1)
        self.assertEqual([row["ordinal"] for row in cleaned["prices"]], [0, 2])
        self.assertTrue(all(row["volume"] == 0 for row in cleaned["prices"]))
        excluded, = cleaned["exclusions"]
        self.assertEqual(excluded["reason"], "all_zero_price_bar")
        self.assertEqual(excluded["original"]["ordinal"], 1)
        original, = clean.build(self.database, self.quality, ["US:ZERO"], apply_rules=False)["body"]["histories"]
        self.assertEqual(len(original["prices"]), 3)
        self.assertEqual(cleaned["distributions"], original["distributions"])
        self.assertEqual(cleaned["splits"], original["splits"])
        self.assertEqual(cleaned["distributions"][0]["ex_date"], date(2025, 12, 16))
        record(self.artifact, artifact)
        self.assertEqual(clean.replay(self.database, self.quality, self.artifact), artifact)
        with self.assertRaisesRegex(ValueError, "Blocked history"):
            clean.build(self.database, self.quality, ["US:BAD"])

    def test_legacy_artifact_replays_without_the_new_rule_fields(self):
        artifact = clean.build(self.database, self.quality, ["US:MOCK"], version=1)
        self.assertNotIn("all_zero_bar_rule_version", artifact["body"])
        self.assertNotIn("missing_zero_bar_sessions", artifact["body"]["histories"][0])
        record(self.artifact, artifact)
        self.assertEqual(artifact, clean.replay(self.database, self.quality, self.artifact))

    def test_overlapping_exclusions_record_the_original_row_once(self):
        prices = [dict(receipt=1, ordinal=i, session=date(2025, 12, 15+i), sha256="0"*64)
                  for i in range(3)]
        trading = dict(excluded_prices=[dict(prices[0], reason="before_first_trade")],
                       retained_rows=2, excluded_rows=1, source_rows_sha256=digest(json_bytes(prices)),
                       evidence_sha256="1"*64)
        retained, excluded, _ = clean.partition(prices, trading, {(1, 0), (1, 1)})
        self.assertEqual(retained, prices[2:])
        self.assertEqual([item["original"] for item in excluded], prices[:2])
        self.assertEqual([item["reason"] for item in excluded], ["before_first_trade", "all_zero_price_bar"])

    def test_rejects_forked_quality_and_changed_reviewed_source(self):
        checkpoint = dict(self.quality["checkpoint"], receipt_lineage_sha256="0"*64)
        with self.assertRaisesRegex(ValueError, "different receipt history"):
            clean.build(self.database, dict(self.quality, checkpoint=checkpoint), ["US:MOCK"])
        with patch.object(dates, "BATCH_INPUTS", {"MOCK": ("NASDAQ", "0"*64)}):
            with self.assertRaisesRegex(ValueError, "rules no longer match"):
                clean.build(self.database, self.quality, ["US:MOCK"])

    def test_rejects_resealed_dataset_with_altered_prices(self):
        artifact = clean.build(self.database, self.quality, ["US:MOCK"])
        artifact["body"]["histories"][0]["prices"][0]["close_price"] = "42"
        artifact["sha256"] = digest(json_bytes(artifact["body"]))
        record(self.artifact, artifact)
        with self.assertRaisesRegex(ValueError, "replay differs"):
            clean.replay(self.database, self.quality, self.artifact)

    def test_replay_requires_a_private_regular_file(self):
        record(self.artifact, clean.build(self.database, self.quality, ["US:MOCK"]))
        link = self.artifact.with_name("symlink.json")
        link.symlink_to(self.artifact)
        with self.assertRaises(OSError):
            clean.replay(self.database, self.quality, link)
        self.artifact.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "private regular dataset"):
            clean.replay(self.database, self.quality, self.artifact)

    def test_private_handoff_from_restored_archive(self):
        from quantlab import world_handoff as handoff

        folder = self.source.parent / "pin"
        self.source.chmod(0o600)
        with patch.object(historian, "now", return_value=datetime.fromisoformat("2026-01-02T00:00:00+00:00")):
            checksum = handoff.pin(self.source, self.database, ["US:MOCK", "TO:XIU"], folder)
            self.assertEqual(handoff.verify(folder, checksum)["scope"], ["TO:XIU", "US:MOCK"])
            self.assertEqual(handoff.rebuild(self.source, folder, checksum), checksum)
            with self.assertRaisesRegex(ValueError, "already exists"):
                handoff.pin(self.source, self.database, ["US:MOCK"], folder)
        for name in ("cleaned-dataset.json", "batch-quality.json.gz", "manifest.json"):
            with self.subTest(name=name):
                path = folder / name
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    handoff.rebuild(self.source, folder, checksum)
                path.write_bytes(original)

        with self.assertRaisesRegex(ValueError, "manifest checksum"):
            handoff.rebuild(self.source, folder, "1" * 64)
        with patch.object(dates, "RULE_VERSION", 999), self.assertRaisesRegex(ValueError, "differs"):
            handoff.rebuild(self.source, folder, checksum)

    def test_handoff_rejects_manifest_with_inconsistent_scope(self):
        from quantlab import world_handoff as handoff
        folder = self.source.parent / "pin"
        self.source.chmod(0o600)
        handoff.pin(self.source, self.database, ["US:MOCK"], folder)
        path = folder / "manifest.json"
        data = json.loads(path.read_bytes())
        data["scope"] = ["US:OTHER"]
        path.write_bytes(json_bytes(data))
        with self.assertRaisesRegex(ValueError, "evidence is inconsistent"):
            handoff.verify(folder, digest(path.read_bytes()))
