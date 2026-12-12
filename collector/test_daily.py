"""Offline daily collection with synthetic bars, credentials, transport and clock."""
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import collect
import daily
import universe


class DailyFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.days = self.root / "days"
        self.clock = datetime(2026, 12, 14, 23, 15, tzinfo=UTC)
        self.first = self.days / "2026-12-14"
        self.secret = b"synthetic-token"
        self.enterContext(patch.object(collect, "now", side_effect=lambda: self.clock))
        self.enterContext(patch.object(collect.time, "sleep", side_effect=self.advance))
        self.token = self.enterContext(patch.object(collect, "token", return_value=self.secret))
        self.request = self.enterContext(patch.object(collect, "request", side_effect=self.reply))
        self.disk = self.enterContext(patch.object(daily.shutil, "disk_usage"))
        self.disk.return_value.free = 10**10

    def advance(self, seconds):
        self.clock += timedelta(seconds=seconds)

    def reply(self, symbol, kind, first, through, key):
        today = self.clock.astimezone(collect.NY).date()
        sessions = collect.sessions(today, today + collect.DAY)
        if (first, through, key) != (sessions[0], sessions[-1], self.secret):
            raise AssertionError("Wrong request bounds or credential")
        rows = []
        if kind == "eod":
            rows = [dict(date=d, open=2, high=3, low=1, close=2, adjusted_close=2,
                         volume=100 + universe.SYMBOLS.index(symbol)) for d in sessions]
        elif kind == "div":
            rows = [dict(date="2026-04-01", currency="USD", unadjustedValue=0.1)]
        return 200, None, json.dumps(rows).encode()


class DailyTests(DailyFixture):
    def test_complete_and_idempotent_with_raw_bytes_and_shared_budget(self):
        self.assertEqual(daily.run(self.root), "collected")
        self.assertEqual(daily.run(self.root), "already collected")
        self.assertEqual([call.args[:2] for call in self.request.call_args_list], list(universe.PLAN))
        self.token.assert_called_once()
        with collect.account(self.root) as quota:
            self.assertEqual(quota.status()["remaining"], 4)
            self.assertEqual(quota.times[-1] - quota.times[0], 13 * collect.SPACING)
        receipt = collect.read(self.first / "receipt.json")
        self.assertEqual(receipt["today"], "2026-12-14")
        self.assertIsNone(receipt["previous"])
        self.assertEqual(len(receipt["files"]), 14)
        for call in self.request.call_args_list:
            symbol, kind = call.args[:2]
            name = f"{symbol}-{kind}.json"
            raw = (self.first / name).read_bytes()
            self.assertEqual(raw, self.reply(*call.args)[2])
            item = receipt["files"][name]
            self.assertEqual(item["sha256"], collect.sha(raw))
            self.assertEqual(item["rows"], len(json.loads(raw)))
            self.assertFalse(item["revision"]["review"])
        self.assertFalse((self.root / "weeks").exists())
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(self.secret, path.read_bytes())

    def test_market_holidays_and_window_boundaries_never_backfill(self):
        for stamp, expected in [
            ("2026-06-15T22:14:59", "outside daily window"),
            ("2026-12-14T23:14:59", "outside daily window"),
            ("2026-12-14T23:50:00", "outside daily window"),
            ("2026-12-15T00:05:00", "outside daily window"),
            ("2026-12-19T23:15:00", "market closed"),
            ("2026-12-25T23:15:00", "market closed"),
        ]:
            with self.subTest(stamp=stamp):
                self.clock = datetime.fromisoformat(stamp).replace(tzinfo=UTC)
                self.assertEqual(daily.run(self.root), expected)
        self.token.assert_not_called()
        self.request.assert_not_called()
        self.assertFalse(self.days.exists())
        self.clock = datetime(2026, 6, 15, 22, 15, tzinfo=UTC)
        self.assertEqual(daily.run(self.root), "collected")
        self.assertEqual(list(self.days.iterdir()), [self.days / "2026-06-15"])

    def test_no_start_or_credentials_when_pacing_disk_or_quota_cannot_fit(self):
        self.clock = self.clock.replace(minute=49)
        with self.assertRaisesRegex(collect.Reject, "deadline"):
            daily.run(self.root)
        self.clock = self.clock.replace(minute=15)
        self.disk.return_value.free = 1
        with self.assertRaisesRegex(collect.Reject, "5 GiB"):
            daily.run(self.root)
        self.disk.return_value.free = 10**10
        for _ in range(5):
            collect.reserve(self.root)
        with self.assertRaisesRegex(collect.Reject, "quota"):
            daily.run(self.root)
        self.token.assert_not_called()
        self.request.assert_not_called()
        self.assertFalse(self.days.exists())

    def test_retry_stops_before_spending_a_required_slot(self):
        for _ in range(4):
            collect.reserve(self.root)

        def transient(*args):
            if self.request.call_count == 1:
                return 429, "30", b""
            return self.reply(*args)

        self.request.side_effect = transient
        with self.assertRaisesRegex(collect.Reject, "quota"):
            daily.run(self.root)
        self.request.assert_called_once()
        self.assertFalse((self.first / "SPY-eod.json").exists())
        self.assertTrue((self.first / "failure.json").exists())
        self.assertFalse((self.first / "receipt.json").exists())
        with collect.account(self.root) as quota:
            self.assertEqual(quota.status()["reserved"], 5)
            self.assertEqual(quota.status()["next_allowed_at"],
                             (self.clock + timedelta(seconds=30)).isoformat())

    def test_retry_cannot_spend_time_needed_to_finish(self):
        self.clock = self.clock.replace(minute=48, second=30)
        self.request.side_effect = None
        self.request.return_value = (503, "20", b"")
        with self.assertRaisesRegex(collect.Reject, "deadline"):
            daily.run(self.root)
        self.request.assert_called_once()
        collect.time.sleep.assert_not_called()

    def test_clock_rollback_after_slow_response_stops_before_next_send(self):
        original = collect.write

        def slow(*args):
            self.advance(20)
            return self.reply(*args)

        def jump(path, data):
            original(path, data)
            if path.name == "SPY-eod.json":
                self.advance(-10)

        self.request.side_effect = slow
        with patch.object(collect, "write", side_effect=jump):
            with self.assertRaisesRegex(collect.Reject, "backwards"):
                daily.run(self.root)
        self.request.assert_called_once()
        self.assertFalse((self.first / "receipt.json").exists())

    def test_mislabeled_reordered_and_rebased_bars_fail_closed(self):
        def repeated(symbol, kind, *args):
            status, retry, data = self.reply("SPY", kind, *args)
            if symbol == "BIL":
                rows = json.loads(data)
                for row in rows:
                    row["adjusted_close"] *= 2
                data = json.dumps(rows[::-1]).encode()
            return status, retry, data

        self.request.side_effect = repeated
        with self.assertRaisesRegex(collect.Reject, "SPY and BIL"):
            daily.run(self.root)
        self.assertEqual(self.request.call_count, 4)
        self.assertFalse((self.first / "receipt.json").exists())

    def test_ambiguous_bar_never_becomes_a_revision(self):
        def duplicate(*args):
            status, retry, data = self.reply(*args)
            return status, retry, data.replace(b'"close": 2', b'"close": 1, "close": 2', 1)

        self.request.side_effect = duplicate
        with self.assertRaisesRegex(collect.Reject, "Duplicate JSON"):
            daily.run(self.root)
        self.request.assert_called_once()

    def test_stale_response_is_not_a_new_vintage_and_next_session_uses_last_success(self):
        self.assertEqual(daily.run(self.root), "collected")
        raw = (self.first / "QQQ-eod.json").read_bytes()
        self.clock += collect.DAY
        self.request.side_effect = None
        self.request.return_value = (200, None, b"[]")
        with self.assertRaisesRegex(collect.Reject, "stale"):
            daily.run(self.root)
        failed = self.days / "2026-12-15"
        self.assertTrue((failed / "failure.json").exists())
        self.assertFalse((failed / "receipt.json").exists())
        with self.assertRaises(collect.Reject):
            daily.run(self.root)
        self.assertEqual(self.request.call_count, 15)

        def revised(symbol, kind, *args):
            status, retry, data = self.reply(symbol, kind, *args)
            if symbol == "QQQ":
                rows = json.loads(data)
                rows[-3]["volume"] += 1
                data = json.dumps(rows).encode()
            return status, retry, data

        self.clock += collect.DAY
        self.request.side_effect = revised
        self.assertEqual(daily.run(self.root), "review")
        self.assertEqual(daily.run(self.root), "already collected (review)")
        receipt = collect.read(self.days / "2026-12-16/receipt.json")
        self.assertEqual(receipt["previous"], self.first.name)
        self.assertEqual(receipt["flags"], ["QQQ-eod.json"])
        self.assertEqual((self.first / "QQQ-eod.json").read_bytes(), raw)

    def test_transport_exception_cannot_expose_credential(self):
        self.request.side_effect = OSError("private URL " + self.secret.decode())
        with self.assertRaises(collect.Reject) as error:
            daily.run(self.root)
        self.assertNotIn(self.secret.decode(), str(error.exception))
        self.assertNotIn(self.secret, (self.first / "failure.json").read_bytes())

    def test_interruption_preserves_attempt_and_blocks_rerun(self):
        self.request.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            daily.run(self.root)
        initial = (self.first / "started.json").read_bytes()
        with self.assertRaises(collect.Reject):
            daily.run(self.root)
        self.request.assert_called_once()
        self.assertEqual((self.first / "started.json").read_bytes(), initial)
        self.assertFalse((self.first / "receipt.json").exists())

    def test_response_at_cutoff_is_rejected(self):
        def late(*args):
            result = self.reply(*args)
            self.clock = self.clock.replace(minute=50)
            return result

        self.request.side_effect = late
        with self.assertRaisesRegex(collect.Reject, "late"):
            daily.run(self.root)
        self.assertFalse((self.first / "receipt.json").exists())
        self.request.assert_called_once()


if __name__ == "__main__":
    unittest.main()
