"""Integration drills for daily capture, verification and weekly coexistence."""
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime

import collect as c
import daily
import daily_audit
from test_daily import DailyFixture


class AuditTests(DailyFixture):
    def test_replay_on_restored_archive_without_any_credentials_or_writes(self):
        # The child process uses the actual clock, so simulate dates already past.
        self.clock = datetime(2026, 1, 5, 23, 15, tzinfo=UTC)
        self.request.side_effect = self._january_reply
        daily.run(self.root)
        self.clock += c.DAY
        daily.run(self.root)
        restored = self.root.parent / (self.root.name + "-restore")
        shutil.copytree(self.root, restored)
        self.addCleanup(shutil.rmtree, restored)
        (restored / ".quota.json").unlink()
        (restored / ".lock").unlink()

        def inventory():
            return {p.relative_to(restored): p.stat().st_mtime_ns for p in restored.rglob("*")}

        before = inventory()
        result = subprocess.run([sys.executable, "-I", "-B", daily.__file__, "--verify", restored],
                                env={}, capture_output=True, text=True, check=True)
        self.assertEqual(before, inventory())
        report = json.loads(result.stdout)
        self.assertEqual(report["verified"], 2)
        self.assertEqual(report["latest"], "2026-01-06")
        self.assertEqual(report["review"], {})

    def _january_reply(self, symbol, kind, *args):
        if kind == "div":
            return 200, None, b'[{"date":"2025-12-01","currency":"USD","unadjustedValue":1}]'
        return self.reply(symbol, kind, *args)

    def test_daily_weekly_daily_share_ledger_across_utc_reset(self):
        self.clock = datetime(2026, 12, 18, 23, 15, tzinfo=UTC)
        self.assertEqual(daily.run(self.root), "collected")
        self.clock = datetime(2026, 12, 19, 14, 0, tzinfo=UTC)
        # Weekly split queries include Saturday, while daily requests end on Friday.
        def weekend(symbol, kind, first, through, key):
            if kind == "splits":
                self.assertEqual(through, "2026-12-19")
                return 200, None, b"[]"
            return self.reply(symbol, kind, first, through, key)

        self.request.side_effect = weekend
        self.assertEqual(c.collect(self.root), "collected")
        self.request.side_effect = self.reply
        self.clock = datetime(2026, 12, 21, 23, 15, tzinfo=UTC)
        self.assertEqual(daily.run(self.root), "collected")
        self.assertEqual(self.request.call_count, 34)
        self.assertIn("2026-12-19", c.collect(self.root, audit=True))
        self.assertEqual(daily_audit.verify(self.root), {
            "verified": 2, "latest": "2026-12-21", "review": {},
            "failed": [], "incomplete": [], "missed": []})
        self.assertEqual(c.read(self.days / "2026-12-21/receipt.json")["previous"], "2026-12-18")

    def test_missing_interrupted_and_failed_sessions_remain_distinct(self):
        daily.run(self.root)
        self.clock += 2 * c.DAY
        self.request.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            daily.run(self.root)
        self.clock += c.DAY
        self.request.side_effect = OSError
        with self.assertRaises(c.Reject):
            daily.run(self.root)
        self.clock += c.DAY
        self.request.side_effect = self.reply
        daily.run(self.root)
        report = daily_audit.verify(self.root)
        self.assertEqual(report["missed"], ["2026-12-15"])
        self.assertEqual(report["incomplete"], ["2026-12-16"])
        self.assertEqual(report["failed"], ["2026-12-17"])
        self.assertEqual(report["verified"], 2)

    def test_simultaneous_receipt_and_next_reservation_with_retries(self):
        def slow(*args):
            self.advance(10)
            if self.request.call_count in (1, 10):
                return 503, None, b""
            return self.reply(*args)

        self.request.side_effect = slow
        self.assertEqual(daily.run(self.root), "collected")
        self.assertEqual(self.request.call_count, 16)
        files = c.read(self.first / "receipt.json")["files"]
        self.assertEqual(len(files["SPY-eod.json"]["attempts"]), 2)
        self.assertEqual(sum(len(item["attempts"]) for item in files.values()), 16)
        self.assertEqual(daily_audit.verify(self.root)["verified"], 1)

    def test_missing_last_reservation_on_restore(self):
        daily.run(self.root)
        (self.root / ".quota.json").unlink()
        (self.root / "calls/2026-12-14-13").unlink()
        with self.assertRaisesRegex(c.Reject, "reservation"):
            daily_audit.verify(self.root)

    def test_damaged_previous_snapshot_blocks_collection_before_spending(self):
        daily.run(self.root)
        (self.first / "VNQ-eod.json").write_bytes(b"[]")
        self.clock += c.DAY
        with self.assertRaisesRegex(c.Reject, "checksum"):
            daily.run(self.root)
        self.assertEqual(self.request.call_count, 14)
        self.token.assert_called_once()

    def test_removed_receipt_or_entire_day_cannot_silently_reset_baseline(self):
        daily.run(self.root)
        path = self.first / "receipt.json"
        path.unlink()
        self.clock += c.DAY
        for removed in ("receipt", "folder"):
            with self.subTest(removed=removed):
                if removed == "folder":
                    shutil.rmtree(self.first)
                with self.assertRaisesRegex(c.Reject, "receipt or index"):
                    daily.run(self.root)
                with self.assertRaisesRegex(c.Reject, "receipt or index"):
                    daily_audit.verify(self.root)
        self.assertEqual(self.request.call_count, 14)
        self.token.assert_called_once()

    def test_edited_older_receipt_and_missing_index_block_before_credentials(self):
        daily.run(self.root)
        self.clock += c.DAY
        daily.run(self.root)
        self.clock += c.DAY
        path = self.first / "receipt.json"
        original = path.read_bytes()
        meta = json.loads(original)
        meta["flags"] = ["VNQ-eod.json"]
        path.write_text(json.dumps(meta))
        with self.assertRaisesRegex(c.Reject, "marker changed"):
            daily.run(self.root)
        path.write_bytes(original)
        (self.root / "daily-index/2026-12-14.json").unlink()
        with self.assertRaisesRegex(c.Reject, "receipt or index"):
            daily.run(self.root)
        self.assertEqual(self.request.call_count, 28)
        self.assertEqual(self.token.call_count, 2)

    def test_duplicate_series_rejected_on_replay_even_with_consistent_file_hashes(self):
        daily.run(self.root)
        duplicate = (self.first / "SPY-eod.json").read_bytes()
        (self.first / "QQQ-eod.json").write_bytes(duplicate)
        path = self.first / "receipt.json"
        meta = c.read(path)
        meta["files"]["QQQ-eod.json"]["sha256"] = c.sha(duplicate)
        path.write_text(json.dumps(meta))
        (self.root / "daily-index/2026-12-14.json").write_text(
            json.dumps(daily_audit._evidence(self.first)))
        with self.assertRaisesRegex(c.Reject, "SPY and QQQ"):
            daily_audit.verify(self.root)

    def test_dividend_schedule_corrections_without_a_cash_change(self):
        def rescheduled(symbol, kind, *args):
            status, retry, raw = self.reply(symbol, kind, *args)
            if (symbol, kind) == ("SPY", "div"):
                rows = json.loads(raw)
                updates = (dict(declarationDate="2026-03-26", paymentDate="2026-04-06")
                           if self.clock.day == 14 else
                           dict(declarationDate=None, recordDate="2026-04-01", paymentDate="2026-04-07"))
                rows[0].update(updates)
                raw = json.dumps(rows).encode()
            return status, retry, raw

        self.request.side_effect = rescheduled
        self.assertEqual(daily.run(self.root), "collected")
        self.clock += c.DAY
        self.assertEqual(daily.run(self.root), "review")
        report = daily_audit.verify(self.root)
        self.assertEqual(report["review"], {"2026-12-15": ["SPY-div.json"]})
        item = c.read(self.days / "2026-12-15/receipt.json")["files"]["SPY-div.json"]
        self.assertEqual(item["revision"]["changes"], [
            dict(date="2026-04-01", field="declarationDate", prior="2026-03-26", current=None),
            dict(date="2026-04-01", field="paymentDate", prior="2026-04-06", current="2026-04-07"),
            dict(date="2026-04-01", field="recordDate", prior=None, current="2026-04-01"),
        ])
        self.assertEqual(self.request.call_count, 28)

    def test_action_and_bar_revisions_survive_replay_and_tamper_is_detected(self):
        daily.run(self.root)
        self.clock += c.DAY

        def changed(symbol, kind, *args):
            status, retry, data = self.reply(symbol, kind, *args)
            rows = json.loads(data)
            if (symbol, kind) == ("BIL", "div"):
                rows[0]["unadjustedValue"] = 0.15
            if symbol == "VNQ":
                rows[-2]["volume"] += 1
            return status, retry, json.dumps(rows).encode()

        self.request.side_effect = changed
        self.assertEqual(daily.run(self.root), "review")
        day = "2026-12-15"
        self.assertEqual(daily_audit.verify(self.root)["review"],
                         {day: ["BIL-div.json", "VNQ-eod.json"]})
        path = self.days / day / "receipt.json"
        self.assertEqual(c.read(path)["files"]["BIL-div.json"]["revision"]["changes"],
                         [dict(date="2026-04-01", field="unadjustedValue", prior="0.1", current="0.15")])
        original = path.read_bytes()
        index = self.root / "daily-index" / f"{day}.json"
        original_index = index.read_bytes()
        for route, value in [
            ("previous", None), ("calendar", "0" * 64), ("code/daily.py", "0" * 64),
            ("flags", []), ("status", "collected"), ("files/VNQ-eod.json/rows", 1),
            ("files/VNQ-eod.json/revision/changes", []), ("files/SPY-div.json/attempts", []),
            ("files/BIL-div.json/received", "2026-12-15T22:00:00+00:00"),
        ]:
            with self.subTest(route=route):
                meta = json.loads(original)
                obj = meta
                *keys, key = route.split("/")
                for name in keys:
                    obj = obj[name]
                obj[key] = value
                path.write_text(json.dumps(meta))
                # Exercise semantic replay even when the altered receipt has a matching digest.
                index.write_text(json.dumps(daily_audit._evidence(path.parent)))
                with self.assertRaises(c.Reject):
                    daily_audit.verify(self.root)
        path.write_bytes(original)
        index.write_bytes(original_index)
        (path.parent / "failure.json").write_text("{}")
        with self.assertRaises(c.Reject):
            daily_audit.verify(self.root)
