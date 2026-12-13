import unittest

import audit_world as audit


class PaidAuditTests(unittest.TestCase):
    def test_matches_only_distinct_paid_slots(self):
        stamp = "2026-12-14T22:10:55+00:00"
        day = stamp[:10]
        policy = dict(tier="historian", starts=day, expires="2027-01-01", local_limit=200)
        digest = audit.b.sha(audit.collect.reservation_bytes(stamp, policy))
        calls = {digest:(day, 199)}
        for wrong in ({}, {day:[dict(policy,local_limit=150)]}):
            with self.assertRaises(audit.b.Failure):
                audit.match_paid(calls,wrong,stamp)
        audit.match_paid(calls, {day:[policy]}, stamp)
        self.assertEqual(calls,{})
        with self.assertRaises(audit.b.Failure):
            audit.match_paid(calls, {day:[policy]}, stamp)

    def test_group_binds_exact_order_and_units(self):
        import json
        stamp="2026-12-14T10:00:00+00:00"
        day=stamp[:10]
        policy=dict(tier="historian",starts=day,expires="2027-01-01",local_limit=200,max_batch=400)
        jobs=["eod US AAA","div US AAA"]
        batch=dict(units=2,jobs_sha256=audit.b.sha(json.dumps(jobs).encode()))
        digest=audit.b.sha(audit.collect.reservation_bytes(stamp,policy,batch))
        calls={digest:(day,0)}
        for wrong in (None,jobs[::-1],jobs+["splits US AAA"]):
            with self.assertRaises(audit.b.Failure):
                audit.match_paid(calls,{day:[policy]},stamp,wrong)
        audit.match_paid(calls,{day:[policy]},stamp,jobs)
        self.assertFalse(calls)
