import io
import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import historian_session as s


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.day = date(2026,12,14)
        self.start,self.end = s.window(self.day)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.clock = self.enterContext(patch.object(s.c,"now",return_value=self.start))
        self.policy = dict(tier="historian",starts=str(self.day),expires="2027-01-10",
                           local_limit=200,max_batch=400)
        self.enterContext(patch.object(s.c,"load_subscription",return_value=self.policy))
        self.enterContext(patch.object(s.h.daily,"check_activation"))
        self.token = self.enterContext(patch.object(s.c,"token",return_value=b'test-token'))
        self.get = self.enterContext(patch.object(s.worker,"get"))
        self.output = io.BytesIO()

    def serve(self,*jobs):
        source = io.BytesIO(b"".join(json.dumps(j).encode()+b"\n" for j in jobs))
        s.serve(self.root,self.day,source,self.output)

    def test_arm_without_provider_or_charge(self):
        self.clock.return_value = self.start-timedelta(minutes=48)
        self.serve("ping")
        self.assertEqual(self.output.getvalue().count(b'"ready"'),2)
        with self.assertRaises(s.c.Reject):
            self.serve("active TO")
        self.clock.return_value = self.end
        with self.assertRaises(s.c.Reject):
            self.serve("active TO")
        self.token.assert_not_called()
        self.get.assert_not_called()
        self.assertFalse((self.root/"calls").exists())

    def test_limits_prior_to_spend(self):
        for job in ("active MONEY","eod US AAA",["eod TO ABC","div TO ABC"],
                    ["eod US X"+str(i) for i in range(91)],"active ../xx"):
            with self.subTest(job=str(job)[:20]), self.assertRaises(s.c.Reject):
                self.serve(job)
        self.get.assert_not_called()

    def test_preserves_prefix_on_transport_error(self):
        profile = dict(apiRequestsDate=str(self.day),apiRequests=6,dailyRateLimit=100000)
        self.get.side_effect=[(200,None,json.dumps(profile).encode()),(200,None,b"[]"),OSError()]
        with patch.object(s.worker.time,"sleep"):
            self.serve(["eod US AAA","div US AAA","splits US AAA"])
        data=self.output.getvalue()
        self.assertIn(b'"status":"stop"',data)
        self.assertIn(b'"job":"eod US AAA"',data)
        self.assertNotIn(b"test-token",data)
        self.assertEqual(s.c.Quota(self.root,None).times,[self.start])
        self.assertGreater(s.c.Quota(self.root,None).retry_at,self.start)

    def test_no_requests_outside_window_even_if_waiting_for_lock(self):
        self.clock.return_value = self.end
        with self.assertRaises(s.c.Reject):
            s.worker.handle(self.root,"active TO",window=(self.start,self.end))
        self.get.assert_not_called()
