import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import collect as c
import historian_request as worker


class PaidRequestTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.clock = datetime(2026,12,14,12,tzinfo=UTC)
        self.enterContext(patch.object(c,'now',return_value=self.clock))
        self.policy = self.enterContext(patch.object(c,'load_subscription',return_value=dict(
            starts="2026-12-14", expires="2026-12-15", tier="historian", local_limit=150)))
        self.enterContext(patch.object(worker.h.daily, "check_activation"))
        self.enterContext(patch.object(c,'token',return_value=b'fake-key'))
        self.get = self.enterContext(patch.object(worker,'get'))
        self.profile = dict(apiRequestsDate="2026-12-14",apiRequests=15,dailyRateLimit=100000)

    def test_endpoints(self):
        self.assertEqual(worker.route("exchanges"), ("exchanges-list/", {}))
        self.assertEqual(worker.route("delisted US"), ("exchange-symbol-list/US", {"delisted":"1"}))
        self.assertEqual(worker.route("eod LSE A-B"), ("eod/A-B.LSE", {}))
        for job in ("bulk US","div A/B SPY","eod US A#B","splits US ..","user","eod US XXX,AAPL"):
            with self.assertRaises(c.Reject):
                worker.handle(self.root,job)
        self.get.assert_not_called()

    def test_usage_check_and_ledger(self):
        self.get.side_effect=[(200,None,json.dumps(self.profile).encode()),(200,None,b'[]')]
        meta,data=worker.handle(self.root,"active US")
        self.assertEqual(meta['provider_before'],99985)
        self.assertEqual(meta['available_before'],134)
        self.assertEqual(data,b'[]')
        self.assertEqual(c.Quota(self.root,None).times,[self.clock])
        self.assertNotIn("fake-key",str(meta))

    def test_expired_or_too_close_to_limit(self):
        self.get.return_value=200,None,json.dumps(dict(self.profile,apiRequests=99980,extraLimit=500)).encode()
        with self.assertRaises(c.Reject):
            worker.handle(self.root,"exchanges")
        self.policy.return_value=None
        self.assertEqual(worker.handle(self.root,"exchanges")[0]["status"],"budget")
        self.assertEqual(self.get.call_count,1)
        self.assertEqual(c.Quota(self.root,None).times,[])

    def test_refusal_charged_without_retry(self):
        self.get.side_effect=[(200,None,json.dumps(self.profile).encode()),(429,"20",b"")]
        self.assertEqual(worker.handle(self.root,"active US")[0]["code"],429)
        q=c.Quota(self.root,None)
        self.assertEqual(q.times,[self.clock])
        self.assertGreater(q.retry_at,self.clock)

    def test_groups_require_opt_in_and_replay_exact_cost(self):
        jobs=["eod US AAA", "div US AAA", "splits US AAA"]
        with self.assertRaises(c.Reject):
            worker.handle(self.root,jobs)
        self.get.assert_not_called()
        self.policy.return_value["max_batch"]=3
        self.get.side_effect=[(200,None,json.dumps(self.profile).encode()),(200,None,b"[]"),
                              (403,None,b"")]
        with patch.object(worker.time,"sleep"):
            meta,body=worker.handle(self.root,jobs)
        self.assertEqual(meta,dict(status="http",code=403))
        self.assertEqual(json.loads(body.split(b"\n")[0])["job"],jobs[0])
        self.assertEqual(self.get.call_count,3)
        saved=c.read(self.root/"calls/2026-12-14-00")
        self.assertEqual(saved["batch"],dict(units=3,jobs_sha256=c.sha(json.dumps(jobs).encode())))
        self.assertEqual(c.Quota(self.root,None).times,[self.clock])
        saved["batch"]["units"]=4
        with self.assertRaises(c.Reject):
            c.validate_reservation(saved,self.clock.date(),0)
        with self.assertRaises(c.Reject):
            c.validate_subscription(dict(self.policy.return_value,max_batch=401))

    def test_block_checks_provider_cost_before_reserving(self):
        self.policy.return_value["max_batch"]=400
        self.get.return_value=200,None,json.dumps(dict(self.profile,apiRequests=99799)).encode()
        with self.assertRaises(c.Reject):
            worker.handle(self.root,["eod US AAA","div US AAA"])
        self.assertEqual(c.Quota(self.root,None).times,[])
        self.assertEqual(worker.route("eod BK F&D"),("eod/F%26D.BK",{}))

    def test_group_cannot_consume_scheduled_call_units(self):
        self.policy.return_value.update(policy_version=2, local_limit=500, max_batch=400)
        with patch.object(c, "MAX_PAID_UNITS", 17):
            info, data = worker.handle(self.root, ["eod US AAA", "div US AAA"])
        self.assertEqual((info["status"], info["protected"], info["available"], data),
                         ("budget", 16, 1, b""))
        self.get.assert_not_called()
        self.assertEqual(c.Quota(self.root, None).times, [])
