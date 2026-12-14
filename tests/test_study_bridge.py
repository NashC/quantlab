"""Exercise both pinned archive paths with the same invented three-fund delivery."""

import json
import unittest
from unittest.mock import patch

import test_research_workflow as fixtures
import test_pilot_refresh
from quantlab import study_review, workspace_results
from quantlab import (history_qualification, history_release, market_study, research_workflow,
                      study_bridge as bridge, study_registration as rules, study_workflow)
from quantlab.codec import digest, json_bytes
from quantlab.records import now
from test_history_qualification import DAYS


class BridgeTests(unittest.TestCase):
    def setUp(self):
        f = self.f = fixtures.WorkflowTests()
        self.addCleanup(f.doCleanups)
        with patch.object(test_pilot_refresh.RefreshTests, "delivery",
                          lambda obj, fn=test_pilot_refresh.RefreshTests.delivery: fn(obj, groups=[rules.SYMBOLS])):
            f.setUp()
        f.inputs["symbols"] = ["SPY", "BIL"]
        f.config = bridge.q2_config()
        self.enterContext(patch.object(rules, "LAST", DAYS[-1]))
        for name in ("lineage", "market_study", "research_workflow", "study_workflow"):
            self.enterContext(patch("quantlab." + name + "._provenance",
                                    return_value={"commit": "fixture", "dirty": False}))
        self.enterContext(patch.object(study_review, "LAST", DAYS[-1]))
        self.check = history_qualification.qualify(f.home, f.primary, evidence=f.events, symbols=rules.SYMBOLS)
        self.bundle = f.home / "handoff"
        report = study_review.review(f.home, snapshot=f.primary, reference=f.reference, events=f.events)
        study_review._bundle(self.bundle, report, dict(commit="fixture", dirty=False, code_sha256="fixture",
                                                       lock_sha256="fixture", python="3.13"))

    def read(self, **selections):
        return bridge.cards(self.f.home, bundle=self.bundle, events=self.f.events, selections=selections)

    def treasury(self):
        f = self.f
        path = f.home / "approval.json"
        path.write_bytes(json_bytes(dict(schema_version=1, decision="approve", approved_at_utc=now(),
            snapshot_sha256=f.primary, qualification_sha256=digest(json_bytes(self.check)))))
        release = history_release.publish_release(f.home, f.primary, evidence=f.events, approval=path,
                                                  symbols=rules.SYMBOLS)["release_sha256"]
        owner = f.home / "owner.json"
        owner.write_bytes(json_bytes(dict(rules.template(), decision="register", recorded_at_utc=now(),
                                           release_sha256=release, **dict.fromkeys(rules.OWNER_FIELDS, "Example"))))
        key = rules.register(f.home, owner, f.events)["registration_sha256"]
        return dict(release=release, registration=key)

    def general(self):
        release = self.f.build()
        key = research_workflow.register(self.f.home, json_bytes(self.f.plan(release)))["registration_sha256"]
        return dict(release=release, registration=key)

    def test_missing_unregistered_and_changed_handoff(self):
        self.assertEqual(["MISSING"] * 2, [c["status"] for c in bridge.cards(self.f.home)])
        with self.assertRaises(ValueError):
            self.read(Q2={"study": "b" * 64})
        path = self.bundle / "Q2.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "changed evidence"):
            self.read()
        files = {p.name: p.read_bytes() for p in self.bundle.iterdir() if p.name != "SHA256SUMS"}
        (self.bundle / "SHA256SUMS").write_bytes(study_review.checksums(files))
        with self.assertRaisesRegex(ValueError, "differs from replay"):
            self.read()

    def test_real_registration_execution_confirmation_and_corrupt_ledger(self):
        f = self.f
        a, b = self.treasury(), self.general()
        with patch.object(market_study, "_market_dataset", side_effect=AssertionError), \
                patch.object(research_workflow, "execute", side_effect=AssertionError):
            self.assertEqual([c["status"] for c in self.read(Q1=a, Q2=b)], ["REGISTERED"] * 2)
            self.assertEqual([c["status"] for c in self.read(Q1=dict(release=a["release"]),
                                                              Q2=dict(release=b["release"]))], ["APPROVED"] * 2)
            with self.assertRaises(ValueError):
                self.read(Q1=dict(a, release=b["release"]))
            with self.assertRaises(ValueError):
                self.read(Q2=dict(b, release=a["release"]))
        a["study"] = study_workflow.workflow(f.home, f.events, registration=a["registration"],
                                             execute=True)["pins"]["study"]
        b["study"] = research_workflow.execute(f.home, b["registration"])["study_sha256"]
        first, second = self.read(Q1=a, Q2=b)
        self.assertEqual((first["status"], second["status"]), ("COMPLETE", "COMPLETE"))
        self.assertEqual(len(second["result"]["ledgers"]), 8)
        for card in first, second:
            self.assertEqual(workspace_results.render(card).count('<th scope="row">'), 8)
            self.assertFalse(card["research_authorized"])
            self.assertNotIn("previous_trials", json.dumps(card))
        target = second["result"]["ledgers"]["reference/spy40"]
        (f.home / "history/objects" / target).write_bytes(b"corrupt")
        failed = self.read(Q2=b)[1]
        self.assertEqual(failed["status"], "REPLAY_FAILED")
        self.assertIsNone(failed["result"])

    def test_different_configuration_and_stale_inputs(self):
        self.f.config["fee_bp"] = "6"
        with self.assertRaisesRegex(ValueError, "exact Q2"):
            self.read(Q2=self.general())
        path = self.f.events / "evidence.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            self.read()
