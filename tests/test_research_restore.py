"""Real local encrypted recovery of a synthetic general study. No SSH or Keychain."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_market_study as treasury_fixtures
import test_research_workflow as fixtures
from quantlab import research_workflow as workflow
from quantlab.codec import json_bytes


@unittest.skipUnless(shutil.which("restic"), "optional local Restic binary")
class ResearchRestoreTests(unittest.TestCase):
    def verified_backup(self, fixture, treasury_events=None):
        self.addCleanup(os.umask, os.umask(0o077))
        source = Path(__file__).resolve().parents[1] / "collector" / "backup"
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", [str(source), *sys.path]))
        import audit_research as audit

        b = audit.b
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        home, base = root / "home", root / "backup"
        base.mkdir()
        lab, authority = home / ".quantlab", home / ".authority"
        shutil.copytree(fixture.home / "history", lab / "history")
        if treasury_events is not None:
            shutil.copytree(fixture.events, lab / treasury_events)
        (lab / "runs").mkdir()
        recovery = lab / "recovery/v1"
        recovery.mkdir(parents=True)
        (recovery / "quantlab.bundle").write_bytes(b"synthetic")
        (recovery / "uv.lock").write_bytes(b"synthetic")
        authority.mkdir()
        (authority / "freeze.json").write_bytes(b"{}")
        self.enterContext(patch.multiple(b, BASE=base, HOME=home, LAB=lab, AUTHORITY=authority,
                                         ROOTS=(lab, authority)))
        password = root / "password"
        password.write_text(os.urandom(32).hex())
        args = [shutil.which("restic"), "--no-cache", "-r", str(root / "test-repo"),
                "--password-file", str(password)]

        def local(name, command, *options, data=None):
            self.assertEqual(name, "research")
            return b.run([*args, command, *options], data=data)

        self.enterContext(patch.object(b, "restic", side_effect=local))
        local("research", "init")
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            checkpoint = b.research({}, False, Path(tmp))
        checkpoint["verified_ids"] = [checkpoint["snapshot"]]
        b.save(base / "research.json", checkpoint)
        b.save(base / "status.json", dict(research=dict(ok=True, snapshot=checkpoint["snapshot"],
                                                      restored=checkpoint["restored"])))
        (base / "research.pending").unlink()
        local("research", "check", "--read-data")
        return audit, lab, checkpoint

    def test_general_study_replays_only_from_verified_protected_restore(self):
        fixture = fixtures.WorkflowTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        dataset = fixture.build()
        reg = workflow.register(fixture.home, json_bytes(fixture.plan(dataset)))
        result = workflow.execute(fixture.home, reg["registration_sha256"])
        study = result["study_sha256"]
        audit, lab, checkpoint = self.verified_backup(fixture)
        b, base = audit.b, audit.b.BASE
        (lab / "history/objects" / "later-object").write_bytes(b"New since this backup")
        with patch.object(workflow, "execute", wraps=workflow.execute) as replay:
            report = audit.audit(study)
        restored, key = replay.call_args.args
        self.assertTrue(restored.is_relative_to(base))
        self.assertFalse(restored.exists())
        self.assertEqual((key, replay.call_args.kwargs), (study, {"replay": True}))
        self.assertEqual((report["restore"], report["study_status"], report["ledgers"]),
                         ("VERIFIED", result["status"], 4))
        self.assertFalse(report["research_authorized"])

        with self.assertRaisesRegex(b.Failure, "not protected"):
            audit.audit("0" * 64)
        for path in (lab / "history/research" / study,
                     lab / "history/objects" / result["ledgers"]["reference/mix"]):
            original = path.read_bytes()
            path.write_bytes(b"tampered")
            with self.assertRaisesRegex(b.Failure, "saved history lost or changed"):
                audit.audit(study)
            path.write_bytes(original)

        with patch.object(audit.shutil, "disk_usage", return_value=shutil._ntuple_diskusage(0, 0, b.GIB)):
            with self.assertRaisesRegex(b.Failure, "low space for restore"):
                audit.audit(study)

        with patch.object(b, "restore_research", return_value={}), \
                self.assertRaisesRegex(b.Failure, "restored inventory mismatch"):
            audit.audit(study)
        b.save(base / "research.json", dict(checkpoint, protection_version=2))
        with self.assertRaisesRegex(b.Failure, "refresh research backup"):
            audit.audit(study)

    def test_treasury_study_confirms_with_original_issuer_evidence_from_the_restore(self):
        from quantlab import market_study, study_workflow

        fixture = treasury_fixtures.MarketStudyTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        revision = {"dirty": False, "commit": "fixture"}
        self.enterContext(patch.object(market_study, "_provenance", return_value=revision))
        self.enterContext(patch.object(study_workflow, "_provenance", return_value=revision))
        execution = study_workflow.workflow(fixture.home, fixture.events, registration=fixture._register(), execute=True)
        study = execution["pins"]["study"]
        relative_events = Path("history/issuer-fixture")
        audit, lab, checkpoint = self.verified_backup(fixture, relative_events)
        (lab / relative_events / "evidence.json").write_bytes(b"Changed after backup")

        with patch.object(study_workflow, "workflow", wraps=study_workflow.workflow) as replay:
            report = audit.audit(study, treasury_events=relative_events)
        restored, events = replay.call_args.args
        self.assertTrue(restored.is_relative_to(audit.b.BASE))
        self.assertEqual(events, restored / relative_events)
        self.assertEqual(replay.call_args.kwargs, {"study": study})
        self.assertFalse(restored.exists())
        self.assertEqual((report["restore"], report["study_status"], report["ledgers"]), ("VERIFIED", "VERIFIED", 8))
        self.assertEqual(report["snapshot"], checkpoint["snapshot"])
        self.assertFalse(report["research_authorized"])

        with self.assertRaisesRegex(audit.b.Failure, "study not protected"):
            audit.audit(study)
        with self.assertRaisesRegex(audit.b.Failure, "relative to the QuantLab archive"):
            audit.audit(study, treasury_events=fixture.events)
        with self.assertRaisesRegex(audit.b.Failure, "relative to the QuantLab archive"):
            audit.audit(study, treasury_events=Path("../issuer-fixture"))
        with self.assertRaises((OSError, ValueError)):
            audit.audit(study, treasury_events=Path("history/missing-issuer-fixture"))
