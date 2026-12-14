import json
import tempfile
import unittest
import zlib
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from quantlab import historian as h, historian_forecast as forecast


FIRST = date(2026, 12, 15)
CUTOFF = date(2027, 1, 10)


class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(h, "HOME", self.home))
        self.enterContext(patch.object(h, "ROOT", self.home))
        self.vintage = date(2025, 7, 2)
        self.path = self.home / f"{self.vintage}.sqlite"
        self.db = h.connection(self.path, create=True)
        self.addCleanup(self.db.close)
        self.clock = datetime(2025, 7, 2, tzinfo=UTC)

    def save(self, job, records=()):
        raw = json.dumps(records).encode()
        meta = dict(job=job, status="ok", sha256=h.digest(raw), reserved=self.clock.isoformat(),
                    received=(self.clock+timedelta(seconds=1)).isoformat())
        h.save(self.db, job, meta, raw)
        self.clock += timedelta(seconds=2)
        return len(zlib.compress(raw, 6))

    def check_report(self):
        before = self.path.read_bytes()
        with patch.object(h, "transfer", side_effect=AssertionError("Network call")):
            report = forecast.report(self.vintage, first=FIRST, expires=CUTOFF)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.home.iterdir()), [self.path])
        self.assertFalse(report["progress"]["research_authorized"])
        return report

    def test_directory_rate_never_applied_to_history(self):
        self.save("exchanges", [dict(Code="US"), dict(Code="MONEY")])
        self.save("active US", [dict(Code="A")])
        report = self.check_report()
        self.assertEqual(report["latest_directory_pace"]["saved_per_hour"], 2400)
        self.assertIsNone(report["recent_history_pace"])
        self.assertIsNone(report["known_history_only"]["at_observed_pace"])
        self.assertIsNone(report["storage"]["recent_history"])
        self.assertEqual(report["progress"]["money_pending"], 2)
        self.assertEqual(report["progress"]["known_history_calls_left"], 3)

    def test_trios_deduplication_encoded_names_and_partial_responses(self):
        self.save("exchanges", [dict(Code="US"), dict(Code="TO")])
        self.save("active US", [dict(Code=c) for c in ("A", "A&B", "BAD/NAME")])
        self.save("delisted US", [dict(Code="A")])
        self.save("active TO", [dict(Code="A")])
        self.save("delisted TO")
        self.save("eod US A")
        self.save("div TO A")
        self.save("splits TO A")
        trio_size = sum(self.save(f"{kind} US A&B") for kind in h.KINDS)
        report = self.check_report()
        progress = report["progress"]
        for key in ("responses", "catalogue_pending", "unsupported", "ambiguous_addresses", "addresses"):
            self.assertEqual(progress[key], h.summary(self.db)[key])
        self.assertEqual(progress["known_history_calls_left"], 3)
        self.assertEqual(progress["complete_trios"], 1)
        self.assertEqual(progress["partial_trios"], 2)
        self.assertEqual(progress["empty_directories"], 1)
        self.assertEqual(progress["empty_directory_jobs"], ["delisted TO"])
        self.assertEqual(report["recent_intake"]["prices"]["empty"], 2)
        self.assertEqual(report["recent_intake"]["events"]["div"]["empty"], 2)
        self.assertEqual(report["recent_intake"], h.summary(self.db)["intake"])
        self.assertEqual(report["storage"]["recent_history"]["mean_bytes"], trio_size)
        self.assertIsNone(report["known_history_only"]["at_observed_pace"])

    def test_latest_day_only_and_includes_idle_time(self):
        self.save("exchanges", [dict(Code="US")])
        self.save("active US", [dict(Code=f"A{i}") for i in range(40)])
        self.save("div US A39")
        self.clock += timedelta(days=1)
        for i in range(30):
            for kind in h.KINDS:
                self.save(f"{kind} US A{i}")
            if i == 4:
                self.clock += timedelta(seconds=181)
        report = self.check_report()
        self.assertEqual(report["recent_history_pace"]["responses"], 90)
        self.assertEqual(report["recent_history_pace"]["elapsed_seconds"], 360)
        self.assertEqual(report["recent_history_pace"]["saved_per_hour"], 900)
        self.assertEqual(report["known_history_only"]["at_observed_pace"]["responses_per_day"], 13800)

    def test_exclusive_expiry_and_slot_limited_pace(self):
        plan = forecast.plan(729711, None, first=FIRST, expires=CUTOFF)
        self.assertEqual(plan["full_days"], 26)
        self.assertEqual(plan["at_cap"]["last_utc_day_if_within_policy"], "2026-12-28")
        plan = forecast.plan(26*600+1, None, first=FIRST, expires=CUTOFF, slots=2)
        self.assertEqual(plan["at_cap"]["calls_left_at_expiry"], 1)
        self.assertIsNone(plan["at_cap"]["last_utc_day_if_within_policy"])
        self.assertEqual(forecast.timeline(1, 10, CUTOFF, CUTOFF)["calls_left_at_expiry"], 1)
        with self.assertRaises(ValueError):
            forecast.plan(100, None, first=FIRST, expires=CUTOFF, slots=0)

    def test_complete_delivery_does_not_imply_valid_prices(self):
        records = [("eod US A", 0, '{"empty":1}'), ("eod US B", 1, '{"zero_volume":1}'),
                   ("eod US C", 2, '{"zero_volume":1,"bad":1}'), ("eod US D", 3, '{}'),
                   ("splits US D", 0, '{"empty":1}'), ("div US D", 1, '{"bad":1}')]
        result = h.intake_summary(records)
        self.assertEqual(result["prices"], dict(nonempty=3, empty=1, unflagged=1, zero_volume_only=1,
                                                other_flags=1, rows=6))
        self.assertEqual(result["empty_price_examples"], ["eod US A"])
        self.assertEqual(result["price_issue_counts"], {"zero_volume": 2, "bad": 1})
        self.assertEqual(result["other_price_examples"][0]["job"], "eod US C")
        self.assertEqual(result["events"]["splits"]["flagged_nonempty"], 0)
        self.assertEqual(result["events"]["div"]["flagged_nonempty"], 1)

    def test_only_idle_portion_of_scheduled_break_is_removed(self):
        def sample(start, end):
            return ("eod US A", self.clock.replace(minute=start).isoformat(),
                    self.clock.replace(minute=end).isoformat(), 10, 1)
        speed = forecast.pace([sample(42,43), sample(27,28)])
        self.assertEqual(speed["elapsed_seconds"], 960)
        self.assertEqual(speed["saved_per_hour"], 7.5)
        self.assertEqual(speed["scheduled_idle_seconds"], 840)
        self.assertEqual(speed["saved_per_active_hour"], 60)
        overlap = forecast.pace([sample(27,29), sample(43,44)])
        self.assertEqual(overlap["scheduled_idle_seconds"], 780)
        self.assertEqual(overlap["saved_per_active_hour"], 30)
        running = forecast.pace([sample(27,28), sample(29,30)])
        self.assertEqual(running["scheduled_idle_seconds"], 0)

    def test_saturday_window_and_exclusive_cutoff(self):
        saturday = date(2026,12,19)
        monday = saturday+timedelta(days=2)
        for remaining, days, left in ((60,1,0), (61,2,0), (160,2,0), (161,3,1), (721,9,561)):
            result = forecast.timeline(remaining, 100, saturday, monday, saturday=60)
            self.assertEqual(result["cycles_required"], days)
            self.assertEqual(result["calls_left_at_expiry"], left)
        speed = dict(responses=900, elapsed_seconds=4440, scheduled_idle_seconds=840,
                     saved_per_active_hour=900)
        plan = forecast.plan(30000, speed, first=saturday, expires=monday)
        self.assertEqual(plan["at_observed_pace"]["calls_left_at_expiry"], 3210)

    def test_prior_deliveries_use_matching_triplet_and_check_hashes(self):
        for n in (1, 2):
            folder = self.home / str(n) / "delivery"
            folder.mkdir(parents=True)
            files = {}
            expected = 0
            for kind in h.KINDS:
                path = folder / f"A-{kind}.json"
                raw = json.dumps([kind]*n).encode()
                path.write_bytes(raw)
                files[path.name] = dict(rows=n, sha256=h.digest(raw))
                expected += len(zlib.compress(raw, 6))
            (folder/"receipt.json").write_text(json.dumps(dict(files=files)))
        self.assertEqual(forecast.etf_sizes(self.home), [expected])
        (folder/"A-div.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "hash"):
            forecast.etf_sizes(self.home)

    def test_shortfall_and_missing_archive(self):
        storage = forecast.scenario([1 << 30, 3 << 30], 2, 3 << 30)
        self.assertEqual(storage["remaining_gib_before_overhead"], -1)
        with self.assertRaises(forecast.sqlite3.OperationalError):
            forecast.snapshot(self.home/"missing.sqlite")
        self.assertFalse((self.home/"missing.sqlite").exists())

    def test_database_growth_requires_comparable_samples(self):
        progress = dict(addresses=130, listings=131, directories_saved=2, catalogue_pending=2,
                        unsupported=1, complete_trios=0, partial_trios=0, sqlite_bytes=1000, history_responses=0)
        first = dict(vintage=str(self.vintage), checked_utc=self.clock.isoformat(), progress=progress)
        last = dict(first, checked_utc=(self.clock+timedelta(minutes=15)).isoformat(),
                    storage=dict(additional_archive_bytes=1 << 30),
                    progress=dict(progress, complete_trios=30, history_responses=90,
                                  sqlite_bytes=1000+(30 << 20), known_history_calls_left=300))
        delta = forecast.growth(first,last)
        self.assertFalse(delta["catalogue_hash_compared"])
        with self.assertRaisesRegex(ValueError, "Directory contents"):
            forecast.growth(dict(first,progress=dict(progress,catalogue_sha256="a")),
                            dict(last,progress=dict(last["progress"],catalogue_sha256="b")))
        self.assertEqual(delta["mean_sqlite_bytes_per_trio"], 1 << 20)
        self.assertEqual(delta["same_mix_additional_gib"], 0.098)
        self.assertEqual(delta["average_saved_per_hour"], 360)
        for changed in (dict(first,vintage="2016-10-01"), dict(first,progress=dict(progress,listings=130)),
                        dict(first,checked_utc=last["checked_utc"])):
            with self.assertRaises(ValueError):
                forecast.growth(changed,last)
        last["progress"].update(partial_trios=1)
        self.assertIsNone(forecast.growth(first,last)["margin_gib"])
