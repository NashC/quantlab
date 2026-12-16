import io
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import historian_daily as s


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.start = datetime(2026, 12, 15, 0, 1, tzinfo=UTC)
        self.clock = self.enterContext(patch.object(s.c, "now", return_value=self.start))
        self.policy = dict(tier="historian", starts="2026-12-13", expires="2027-01-10",
                           local_limit=200, max_batch=400)
        self.enterContext(patch.object(s.c, "load_subscription", return_value=self.policy))
        self.enterContext(patch.object(s.h.daily, "check_activation"))
        self.token = self.enterContext(patch.object(s.c, "token", return_value=b'test-token'))
        self.get = self.enterContext(patch.object(s.worker, "get"))
        self.profile = (200, None, json.dumps(dict(apiRequestsDate="2026-12-15", apiRequests=6,
                                                    dailyRateLimit=100000)).encode())

    def serve(self, jobs, day=None):
        payload = "probe" if jobs == "probe" else dict(day=day or str(self.clock.return_value.date()), jobs=jobs)
        source = io.BytesIO(json.dumps(payload).encode()+b"\n")
        output = io.BytesIO()
        s.serve(self.root, source, output)
        return json.loads(output.getvalue().partition(b"\n")[0])

    def test_probe_never_spends(self):
        self.clock.return_value -= timedelta(days=1)
        self.assertEqual(self.serve("probe")["limit"], 54000)
        self.token.assert_not_called()
        self.get.assert_not_called()
        self.assertFalse((self.root / "calls").exists())

    def test_calendar_and_scope(self):
        for clock in (self.start-timedelta(days=1), self.start.replace(minute=28),
                      self.start.replace(hour=20), self.start.replace(day=19, hour=14),
                      datetime(2027, 1, 10, tzinfo=UTC)):
            self.clock.return_value = clock
            with self.assertRaises(s.c.Reject):
                self.serve("active TO")
        self.clock.return_value = self.start
        for job in ("user", "div MONEY AA", "delisted MONEY", "eod TO ../foo", ["eod US A"]*301,
                    ["active US","active TO"], ["splits US A","splits US A"]):
            with self.assertRaises(s.c.Reject):
                self.serve(job)
        with self.assertRaises(s.c.Reject):
            self.serve("active TO", "2026-12-16")
        self.get.assert_not_called()

    def test_interrupted_reservation_counts_toward_limit_on_new_connection(self):
        self.get.side_effect = [self.profile, (200, None, b"[]"), (404, None, b"")]
        with patch.object(s, "LIMIT", 3), patch.object(s.worker.time, "sleep"):
            result = self.serve(["eod TO ABC", "div TO ABC", "splits TO ABC"])
            self.assertEqual(result["code"], 404)
            self.clock.return_value += timedelta(minutes=1)
            self.assertEqual(self.serve("div TO ABC")["status"], "budget")
        self.assertEqual(self.get.call_count, 3)
        self.assertEqual(len(s.c.Quota(self.root, None).times), 1)

    def test_no_extra_credit_and_no_expired_access(self):
        self.get.return_value = (200, None, json.dumps(dict(apiRequestsDate="2026-12-15", apiRequests=99800,
                                                             extraLimit=99999, dailyRateLimit=100000)).encode())
        with self.assertRaises(s.c.Reject):
            self.serve("eod US A")
        self.policy["expires"] = "2026-12-15"
        self.assertEqual(self.serve("eod US A")["status"], "budget")
        self.assertEqual(self.get.call_count, 1)
        self.assertFalse((self.root/"calls").exists())

    def test_transport_before_and_after_paid_reservation(self):
        self.get.side_effect = [TimeoutError("private"), self.profile, TimeoutError("private")]
        self.assertEqual(self.serve("div US ABC"),
                         dict(status="unreserved", reason="usage_lookup_transport"))
        self.assertEqual(s.c.Quota(self.root, None).times, [])
        self.assertEqual(self.serve("div US ABC"), dict(status="stop", reason="transport"))
        quota = s.c.Quota(self.root, None)
        self.assertEqual(quota.times, [self.start])
        self.assertGreater(quota.retry_at, self.start)

    def test_invalid_payload_does_not_look_like_a_transport_retry(self):
        self.get.side_effect = [self.profile, (200, None, b"not an array")]
        self.assertEqual(self.serve("div US ABC"), dict(status="stop", reason="response rejected"))
        self.assertEqual(s.c.Quota(self.root, None).times, [self.start])
