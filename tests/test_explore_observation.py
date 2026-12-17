"""Synthetic P21 policy, publication and isolated replay checks."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import explore_observation as exercise, explore_studies, observation_plan, observation_report
from quantlab.observation_audit import verify
from quantlab.codec import digest, json_bytes
from quantlab.records import record


class ObservationWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(cls.enterClassContext(TemporaryDirectory())).resolve()
        cls.key, cls.body = exercise.rehearse(cls.folder, "volatility")

    def test_calendar_and_settings_sealed_before_any_score(self):
        for rule, lookback in (("momentum", 252), ("volatility", 63)):
            plan = observation_plan.policy(rule)
            self.assertEqual(plan["sessions"].index("2024-12-31"), lookback)
            self.assertEqual(plan["slots"][0]["cutoff_utc"], "2025-01-02T13:00:00+00:00")
            self.assertEqual(plan["slots"][-1]["cutoff_utc"], "2025-06-02T12:00:00+00:00")
            for change in (dict(prospective_approved=True), dict(trading_enabled=True),
                           dict(through="2025-07-02"), dict(fee_bp="0")):
                with self.assertRaisesRegex(ValueError, "Changed rehearsal plan"):
                    exercise._compute(dict(plan, **change), {})
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)
            with patch.object(exercise, "_review", side_effect=ValueError("interrupted")):
                with self.assertRaisesRegex(ValueError, "interrupted"):
                    exercise.rehearse(dest, "volatility")
            self.assertEqual({p.stem for p in dest.glob("*.json")},
                             {self.body["plan_sha256"], self.body["deliveries_sha256"]})

    def test_six_slots_each_horizon_and_frozen_chain(self):
        cases = self.body["cases"]
        self.assertEqual([cases[k]["review"] for k in observation_plan.CASES],
                         ["RECONCILED", "REVIEW_REQUIRED", "UNRESOLVED"])
        for name, case in cases.items():
            previous = self.body["plan_sha256"]
            self.assertEqual(case["timely"] + case["missed"] + case["paused"], 6)
            for ticket, link in zip(case["decisions"], case["chain"], strict=True):
                previous = digest(json_bytes(dict(case=name, previous=previous, decision=ticket)))
                self.assertEqual(previous, link)
        self.assertEqual(cases["routine"]["timely"], 6)
        revised = cases["revision"]
        self.assertEqual([t["status"] for t in revised["decisions"]],
                         ["ORDER", "MISSED", "ORDER", "ORDER", "PAUSED", "PAUSED"])
        self.assertEqual(revised["decisions"][0], cases["routine"]["decisions"][0])
        self.assertEqual(revised["decisions"][1]["missing"], ["2025-01-31"])
        self.assertEqual(revised["decisions"][4]["revisions"], ["2024-12-31"])
        outage = cases["outage"]
        self.assertEqual(outage["pending"], ["2025-03-03"])
        self.assertEqual(outage["account"]["marks"][-1]["date"], "2025-02-28")
        self.assertEqual(outage["account"]["marks"], cases["routine"]["account"]["marks"][:39])
        self.assertEqual(outage["decisions"][:3], cases["routine"]["decisions"][:3])

    def test_restore_uses_only_the_three_linked_documents(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)
            for value in exercise.documents(self.folder, self.key):
                record(dest / (digest(json_bytes(value)) + ".json"), value)
            rebuilt = exercise.replay(dest, self.key)
            self.assertEqual(observation_report.render(rebuilt), observation_report.render(self.body))
            path = dest / (self.body["deliveries_sha256"] + ".json")
            path.unlink()
            with self.assertRaises(ValueError):
                exercise.replay(dest, self.key)
            record(path, {})
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                exercise.replay(dest, self.key)

    def test_rehashed_substitute_deliveries_and_results_do_not_replay(self):
        body, _, inputs = exercise.documents(self.folder, self.key)
        inputs["routine"][0]["SPY"]["close"] = "0.01"
        modified = dict(body, deliveries_sha256=explore_studies._put(self.folder, inputs))
        with self.assertRaisesRegex(ValueError, "sealed synthetic"):
            exercise.replay(self.folder, explore_studies._put(self.folder, modified))
        body["cases"]["outage"]["pending"] = []
        with self.assertRaisesRegex(ValueError, "differs from replay"):
            exercise.replay(self.folder, explore_studies._put(self.folder, body))

    @unittest.skipUnless(shutil.which("restic"), "Restic required for the disposable encrypted exercise")
    def test_encrypted_recovery_is_isolated_and_reproduces_the_report(self):
        from quantlab.observation_recovery import drill
        before = set(self.folder.iterdir())
        proof = drill(self.folder, self.key)
        self.assertEqual(proof["state"], "SYNTHETIC_RESTORE_VERIFIED")
        self.assertFalse(proof["retained_backup"])
        self.assertEqual(len(proof["documents"]), 3)
        self.assertEqual(proof["result_sha256"], self.key)
        self.assertEqual(proof["report_sha256"], digest(observation_report.render(self.body).encode()))
        self.assertEqual(set(self.folder.iterdir()), before)

    def test_raw_audit_rejects_internally_consistent_but_wrong_tickets(self):
        for field, replacement in (("cutoff_utc", "2025-01-02T13:00:01+00:00"),
                                   ("statistic", "3"), ("spy_weight", "0.4321"),
                                   ("evidence_sha256", "0" * 64), ("status", "MISSED")):
            body, plan, inputs = exercise.documents(self.folder, self.key)
            case = body["cases"]["routine"]
            case["decisions"][0][field] = replacement
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(plan, inputs["routine"], case["decisions"], case["account"])

    def test_audit_rejects_unobserved_fill_rewritten_balances_and_fee_drift(self):
        for row, field in (("fills", "spy_close"), ("marks", "cost_usd"), ("marks", "cash_usd"),
                           ("marks", "drift"), ("marks", "reconciled_utc")):
            body, plan, inputs = exercise.documents(self.folder, self.key)
            case = body["cases"]["outage"]
            case["account"][row][-1][field] = "999"
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(plan, inputs["outage"], case["decisions"], case["account"])

    def test_display_and_authority_are_separate(self):
        page = observation_report.render(self.body)
        self.assertIn("Synthetic only", page)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("<script", page)
        for field in ("research_authorized", "prospective_approved", "trading_enabled"):
            with self.assertRaises(ValueError):
                observation_report.render(dict(self.body, **{field: True}))
        self.assertEqual(json.loads(json_bytes(self.body)), self.body)
