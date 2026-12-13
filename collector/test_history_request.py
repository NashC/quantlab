"""No real credentials, reservations or provider traffic."""
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import actions
import collect as c
import history_request as h
from test_daily import DailyFixture


ID = "a" * 32
REQUEST = ID + " - SPY eod 2007-05-30 2026-12-11"


class ScheduledBudgetTests(DailyFixture):
    def test_share_quota_with_both_scheduled_jobs(self):
        self.enterContext(patch.object(h.daily, "check_activation"))
        (self.root / "actions").mkdir()
        c.write(self.root / "actions/start.txt", b"2026-12-14\n")
        self.assertEqual(h.daily.run(self.root), "collected")
        info, _ = h.handle(self.root, "budget")
        self.assertEqual((info["protected"], info["available"]), (2, 2))
        self.advance(600)
        self.assertEqual(actions.run(self.root), "collected")
        info, _ = h.handle(self.root, "budget")
        self.assertEqual((info["protected"], info["available"]), (0, 2))
        self.assertEqual(self.request.call_count, 16)


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.clock = datetime(2026, 12, 14, 12, tzinfo=UTC)
        self.enterContext(patch.object(c, "now", side_effect=lambda: self.clock))
        self.enterContext(patch.object(c.time, "sleep", side_effect=self.advance))
        self.activation = self.enterContext(patch.object(h.daily, "check_activation"))
        self.token = self.enterContext(patch.object(c, "token", return_value=b"synthetic-token"))
        self.send = self.enterContext(patch.object(c, "request", return_value=(200, None, b"[]")))

    def advance(self, seconds):
        self.clock += timedelta(seconds=seconds)

    def test_historian_allowance_is_scoped_shared_and_expires_at_utc_midnight(self):
        self.clock -= timedelta(days=1)
        week = self.root / "weeks/2026-12-12"
        week.mkdir(parents=True)
        with c.account(self.root) as quota:
            c.write(week / "started.json", {"started": self.clock.isoformat()})
            for _ in range(18):
                quota.reserve()
            c.write(week / "receipt.json", {"completed": self.clock.isoformat()})
        self.assertEqual(h.handle(self.root, "budget")[0]["available"], 15)
        for bad in (REQUEST, REQUEST.replace("SPY", "TLT").replace("05-30", "05-31")):
            self.assertEqual(h.handle(self.root, bad)[0]["available"], 0)
        self.token.assert_not_called()
        for i, symbol in enumerate(("EEM", "EFA", "GLD", "TLT", "VNQ")):
            for j, kind in enumerate(c.ENDPOINTS):
                req = f"{3*i+j:032x} - {symbol} {kind} 2007-05-30 2026-12-11"
                self.assertEqual(h.handle(self.root, req)[0]["status"], "ok")
                with c.account(self.root) as quota:
                    self.assertEqual(quota.status()["remaining"], 0)
                    with self.assertRaisesRegex(c.Reject, "exhausted"):
                        quota.reserve()
        self.assertTrue(h.handle(self.root, req)[0]["replayed"])
        self.assertEqual(h.handle(self.root, REQUEST.replace("SPY", "TLT"))[0]["available"], 0)
        self.assertEqual(self.send.call_count, 15)
        self.assertEqual(h.handle(self.root, "budget")[0]["available"], 27)
        for bad in ("BIL eod 2007-05-30 2026-12-11", "TLT div 2007-05-30 2026-12-11",
                    "SPY eod 1993-01-29 2026-12-10", "QQQ splits 1993-01-29 2026-12-11"):
            self.assertEqual(h.handle(self.root, f"{ID} - {bad}")[0]["available"], 0)
        with c.account(self.root, backfill="budget") as quota:
            with self.assertRaisesRegex(c.Reject, "exhausted"):
                quota.reserve()
        self.assertEqual(len(h.INCEPTION), 9)
        for i, (symbol, first) in enumerate(h.INCEPTION.items()):
            for j, kind in enumerate(c.ENDPOINTS):
                req = f"{33+3*i+j:032x} - {symbol} {kind} {first} 2026-12-11"
                self.assertEqual(h.handle(self.root, req)[0]["status"], "ok")
                self.assertEqual(c.Quota(self.root, None).times[-1], self.clock)
        self.assertEqual(h.handle(self.root, "budget")[0]["available"], 0)
        self.assertTrue(h.handle(self.root, req)[0]["replayed"])
        self.assertEqual(h.handle(self.root, f"{ID} - SPY eod 1993-01-29 2026-12-11")[0]["available"], 0)
        self.assertEqual(self.send.call_count, 42)
        times = c.Quota(self.root, None).times
        self.assertEqual(len(times), 60)
        self.assertTrue(all(b - a >= c.SPACING for a, b in zip(times, times[1:])))
        self.clock = self.clock.replace(day=14, hour=0, minute=0, second=0, microsecond=0)
        info, _ = h.handle(self.root, "budget")
        self.assertEqual((info["remaining"], info["protected"], info["available"]), (18, 16, 2))
        last = self.root / "calls/2026-12-13-32"
        last.write_text('{"reserved":"' + times[-1].isoformat() + '"}')
        with self.assertRaisesRegex(c.Reject, "Invalid quota history"):
            c.Quota(self.root, None)

    def test_protect_weekday_and_preserve_exact_bytes(self):
        info, _ = h.handle(self.root, "budget")
        self.assertEqual((info["available"], info["protected"]), (2, 16))
        self.token.assert_not_called()
        self.send.return_value = 200, None, b" [ ]\n"
        for letter in "ab":
            request = REQUEST.replace(ID, letter * 32)
            meta, raw = h.handle(self.root, request)
            self.assertEqual((meta["request"], meta["sha256"], raw), (request, c.sha(b" [ ]\n"), b" [ ]\n"))
            self.assertNotIn("synthetic-token", str(meta))
        self.assertEqual(h.handle(self.root, REQUEST.replace(ID, "c" * 32))[0]["available"], 0)
        self.assertTrue(h.handle(self.root, REQUEST)[0]["replayed"])
        self.assertEqual((self.send.call_count, self.token.call_count), (2, 2))
        times = c.Quota(self.root, None).times
        self.assertEqual(len(times), 2)
        self.assertGreaterEqual(times[1] - times[0], c.SPACING)
        self.send.assert_called_with("SPY", "eod", "2007-05-30", "2026-12-11", b"synthetic-token")

    def test_sector_and_industry_calls_require_paid_term_but_cache_replay_is_free(self):
        policy = dict(tier="historian", starts="2026-12-14", expires="2026-12-15", local_limit=120)
        self.assertEqual(len(h.ARCHIVE_ONLY), 28)
        self.assertTrue(h.ARCHIVE_ONLY.isdisjoint(h.universe.SYMBOLS))
        with patch.object(c, "load_subscription", return_value=policy):
            info, _ = h.handle(self.root, "budget")
            self.assertEqual((info["subscription"], info["available"]), (policy, 104))
            for i, symbol in enumerate(sorted(h.ARCHIVE_ONLY)):
                request = f"{i:032x} - {symbol} eod 2024-01-02 2026-12-11"
                self.assertEqual(h.handle(self.root, request)[0]["status"], "ok")
            self.clock += timedelta(days=1)
            self.assertTrue(h.handle(self.root, request)[0]["replayed"])
            for symbol in ("XLRE", "KRE"):
                info, _ = h.handle(self.root, f"{ID} - {symbol} eod 2024-01-02 2026-12-11")
                self.assertEqual((info["status"], info["subscription"], info["available"]), ("budget", None, 2))
            self.assertEqual(self.token.call_count, 28)
            self.assertEqual(self.send.call_count, 28)

    def test_weekend_and_reset_margin(self):
        self.clock += timedelta(days=5)
        self.assertEqual(h.handle(self.root, "budget")[0]["available"], 12)
        self.clock = self.clock.replace(hour=23, minute=59)
        with self.assertRaises(c.Reject):
            h.handle(self.root, REQUEST)
        self.token.assert_not_called()
        self.send.assert_not_called()

    def test_lost_reply_is_replayed_then_replaced_only_after_acknowledgement(self):
        header, raw = h.handle(self.root, REQUEST)
        replay, original = h.handle(self.root, REQUEST)
        self.assertEqual((replay, original), (dict(header, replayed=True), raw))
        self.assertEqual(self.token.call_count, 1)
        with self.assertRaisesRegex(c.Reject, "out of sequence"):
            h.handle(self.root, REQUEST.replace("eod", "div"))
        prior = c.sha(h._frame(header, raw))
        req = f"{ID} {prior} SPY div 2007-05-30 2026-12-11"
        h.handle(self.root, req)
        with self.assertRaisesRegex(c.Reject, "out of sequence"):
            h.handle(self.root, REQUEST)
        cache = self.root / "history-cache" / ID
        cache.write_bytes(cache.read_bytes() + b"x")
        with self.assertRaisesRegex(c.Reject, "Damaged"):
            h.handle(self.root, req)
        self.assertEqual(self.send.call_count, 2)

    def test_empty_daily_receipt_cannot_release_reserved_capacity(self):
        folder = self.root / "days" / "2026-12-14"
        folder.mkdir(parents=True)
        c.write(folder / "receipt.json", {})
        with self.assertRaisesRegex(c.Reject, "scheduled receipt"):
            h.handle(self.root, REQUEST)
        self.token.assert_not_called()
        self.send.assert_not_called()

    def test_error_charges_once_and_shares_cooldown(self):
        self.send.return_value = 429, "600", b"private provider message"
        self.assertEqual(h.handle(self.root, REQUEST), (dict(status="http", code=429), b""))
        with self.assertRaisesRegex(c.Reject, "Retry-After"):
            h.handle(self.root, REQUEST)
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(c.Quota(self.root, None).retry_at, self.clock + timedelta(seconds=600))

    def test_timeout_is_charged_and_never_retried(self):
        self.send.side_effect = TimeoutError()
        with self.assertRaisesRegex(c.Reject, "Transport"):
            h.handle(self.root, REQUEST)
        self.assertEqual(len(c.Quota(self.root, None).times), 1)
        self.assertEqual(self.send.call_count, 1)

    def test_invalid_scope_or_missing_deployment_does_not_spend(self):
        for request in ("ABC eod 2020-01-01 2024-01-02", "SPY bulk 2020-01-01 2024-01-02",
                        "SPY eod 2020-01-01 2026-12-14", "SPY div 2025-01-01 2024-12-31"):
            with self.assertRaises(c.Reject):
                h.handle(self.root, ID + " - " + request)
        self.activation.side_effect = c.Reject("Deployment missing")
        with self.assertRaises(c.Reject):
            h.handle(self.root, REQUEST)
        self.token.assert_not_called()
        self.send.assert_not_called()
