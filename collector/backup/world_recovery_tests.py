"""No provider, live archive or credentials."""
import json
import sqlite3
import unittest
from unittest.mock import patch
from datetime import date

import audit_world_recovery as proof


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.day = date(2026, 12, 17)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE responses(job TEXT)")
        self.db.execute("CREATE TABLE batches(slot TEXT, jobs TEXT, completed INTEGER)")
        self.jobs = ["eod US A", "div US A", "splits US A"]
        self.db.executemany("INSERT INTO responses VALUES (?)", [(j,) for j in ["exchanges", *self.jobs]])
        stamp = "2026-12-17T01:00:00+00:00"
        self.db.execute("INSERT INTO batches VALUES (?,?,3)", (stamp, json.dumps(self.jobs)))
        policy = dict(tier="historian", starts=str(self.day), expires="2027-01-01",
                      local_limit=200, max_batch=300)
        batch = dict(units=3, jobs_sha256=proof.b.sha(json.dumps(self.jobs).encode()))
        raw = proof.audit_history.collect.reservation_bytes(stamp, policy, batch)
        self.ledger = dict(history={"calls/2026-12-17-00":proof.b.sha(raw)},
                           subscriptions={str(self.day):[policy]})
        self.previous = dict(vintage=proof.monitor.VINTAGE, starts="2026-12-16T00:00:00+00:00",
                             in_flight=self.jobs, requested=3, baseline=1, directories=0, histories=0)
        self.current = dict(vintage=proof.monitor.VINTAGE, baseline=1, histories=3, requested=3,
                            prior_recovery=dict(starts=self.previous["starts"], charged_group_units=3, saved_prefix=0))

    def check(self):
        return proof.check_recovery(self.db, self.day, self.previous, self.current, self.ledger)

    def test_restore_binds_jobs_and_ledger(self):
        self.assertEqual(self.check(), dict(recovered=3, matched_units=3, saved=3, unsaved_reserved=0))
        self.ledger["history"].clear()
        with self.assertRaises(proof.b.Failure):
            self.check()

    def test_unordered_or_partial_tail_rejected(self):
        self.previous["in_flight"] = self.jobs[::-1]
        with self.assertRaisesRegex(ValueError, "ordered recovery"):
            self.check()
        self.previous["in_flight"] = self.jobs
        self.db.execute("UPDATE batches SET completed=2")
        with self.assertRaisesRegex(ValueError, "Partial"):
            self.check()

    def test_later_partial_charge_requires_exact_terminal_evidence(self):
        stamp = "2026-12-17T02:00:00+00:00"
        jobs = ["eod US B", "div US B", "splits US B"]
        self.db.execute("INSERT INTO batches VALUES (?,?,1)", (stamp, json.dumps(jobs)))
        self.db.execute("INSERT INTO responses VALUES (?)", (jobs[0],))
        policy, = self.ledger["subscriptions"][stamp[:10]]
        batch = dict(units=3, jobs_sha256=proof.b.sha(json.dumps(jobs).encode()))
        raw = proof.audit_history.collect.reservation_bytes(stamp, policy, batch)
        self.ledger["history"]["calls/2026-12-17-01"] = proof.b.sha(raw)
        self.current.update(state="provider_stop", reason_code="paid_transport", current=jobs[1],
                            last_confirmed_job=jobs[0], group_reserved_units=3, histories=4, requested=6)
        self.assertEqual(self.check(), dict(recovered=3, matched_units=6, saved=4, unsaved_reserved=2))
        for field, wrong in (("current", jobs[2]), ("requested", 5), ("state", "downloading"),
                              ("last_confirmed_job", "wrong"), ("group_reserved_units", 1)):
            with patch.dict(self.current, {field:wrong}), self.assertRaises(ValueError):
                self.check()

    def test_prior_charge_and_audit_base(self):
        self.current["prior_recovery"]["saved_prefix"] = 1
        with self.assertRaises(ValueError):
            self.check()
        self.current["baseline"] = 2
        self.assertEqual(proof.expected_tail(self.previous, self.current), self.jobs[1:])
        self.current["prior_recovery"]["charged_group_units"] = 2
        with self.assertRaises(ValueError):
            self.check()

    def test_saved_partial_is_checked_at_the_prior_boundary(self):
        self.db.execute("ALTER TABLE responses ADD COLUMN reserved TEXT")
        self.db.execute("UPDATE responses SET job='eod US Z', reserved='2026-12-16T01:00:01+00:00' WHERE rowid=1")
        jobs = ["eod US Z", *self.jobs]
        self.previous.update(baseline=0, requested=4, in_flight=jobs)
        self.current["prior_recovery"].update(saved_prefix=1, charged_group_units=4)
        stamp = "2026-12-16T01:00:00+00:00"
        self.db.execute("INSERT INTO batches VALUES (?,?,1)", (stamp, json.dumps(jobs)))
        policy = dict(tier="historian", starts=stamp[:10], expires="2027-01-01", local_limit=200, max_batch=300)
        batch = dict(units=4, jobs_sha256=proof.b.sha(json.dumps(jobs).encode()))
        raw = proof.audit_history.collect.reservation_bytes(stamp, policy, batch)
        self.ledger["history"]["calls/2026-12-16-00"] = proof.b.sha(raw)
        self.ledger["subscriptions"][stamp[:10]] = [policy]
        self.assertEqual(self.check(), dict(recovered=3, matched_units=3, saved=3, unsaved_reserved=0))
        self.db.execute("UPDATE responses SET job='eod US X' WHERE rowid=1")
        with self.assertRaisesRegex(ValueError, "prior prefix"):
            self.check()

    def test_concurrent_snapshot_replacement_invalidates_audit(self):
        start = dict(collector=dict(snapshot="a"), research=dict(snapshot="b"))
        refreshed = dict(start, research=dict(snapshot="b", checked="later"))
        self.assertTrue(proof.same_snapshots(start, refreshed))
        for name in start:
            self.assertFalse(proof.same_snapshots(start, {**start, name:dict(snapshot="new")}))

    def test_source_tree_has_both_tool_sets(self):
        for name in ("xnys.txt", "collect.py", "actions.py", "daily.py"):
            self.assertTrue((proof.b.TOOLS / name).is_file())
        self.assertTrue((proof.b.BACKUP_TOOLS / "quality.py").is_file())
