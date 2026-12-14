"""Synthetic tests only. No SSH, Keychain or real archives."""
import fcntl
import hashlib
import io
import os
import shutil
import sys
from contextlib import redirect_stdout
import json
import tarfile
import tempfile
import unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path
from unittest.mock import patch

import backup as b


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(b, "BASE", self.root))
        self.run_command = self.enterContext(patch.object(b, "run", return_value=b""))

    def test_unchanged_is_skipped_until_weekly_rehearsal(self):
        prior = dict(snapshot="head", digest="digest", restored=b.stamp())
        self.assertFalse(b.needs_restore(prior, "digest", False))
        self.assertTrue(b.needs_restore(prior, "digest", True))
        self.assertTrue(b.needs_restore(prior, "changed", False))
        prior["restored"] = (datetime.now(UTC) - timedelta(days=8)).isoformat()
        self.assertTrue(b.needs_restore(prior, "digest", False))

    def test_missing_repository_history_fails_closed(self):
        prior = dict(snapshot="a" * 64, verified_ids=["b" * 64, "a" * 64])
        self.run_command.return_value = json.dumps([dict(id=prior["snapshot"])]).encode()
        with self.assertRaisesRegex(b.Failure, "verified snapshot missing"):
            b.inventory("collector", prior)
        with self.assertRaisesRegex(b.Failure, "missing local checkpoint"):
            b.inventory("collector", {})

    def test_both_vaults_reject_right_id_with_wrong_source_digest(self):
        prior = dict(snapshot="a" * 64, digest="d" * 64)
        for name in ("collector", "research"):
            row = dict(id=prior["snapshot"], tags=["quantlab-" + "b" * 64])
            self.run_command.return_value = json.dumps([row]).encode()
            with self.assertRaisesRegex(b.Failure, "tag mismatch"):
                b.inventory(name, prior)

    def test_future_restore_timestamp_forces_a_new_verification(self):
        prior = dict(digest="x", restored=(datetime.now(UTC) + timedelta(days=1)).isoformat())
        self.assertTrue(b.needs_restore(prior, "x", False))

    def test_restore_id_from_successful_backup_survives_interruption(self):
        new = "c" * 64
        prior = dict(snapshot="a" * 64, digest="prior")
        rows = [dict(id="b" * 64, tags=["quantlab-new"])]
        self.run_command.return_value = json.dumps(dict(message_type="summary", snapshot_id=new)).encode()
        self.assertEqual(b.snapshot("collector", prior, rows, "new", [], b"x"), new)
        rows.insert(0, dict(id=new, tags=["quantlab-new"]))
        self.assertEqual(b.snapshot("collector", prior, rows, "new", [], b"x"), new)
        self.run_command.assert_called_once()

    def test_incomplete_backup_summary_is_never_reused(self):
        self.run_command.return_value = b'{"message_type":"summary"}'
        with self.assertRaises(b.Failure):
            b.snapshot("research", {}, [], "digest", [], b"")
        self.assertNotIn("id", json.loads((self.root / "research.pending").read_bytes()))

    def test_deadline_accounts_for_daylight_saving(self):
        for day, hour in (("2026-03-08", 22), ("2026-11-01", 23)):
            after = datetime.fromisoformat(f"{day}T{hour}:05:00+00:00")
            before = after - timedelta(seconds=1)
            self.assertEqual(b.due_week(after), after.date() - timedelta(days=1))
            self.assertEqual(b.due_week(before), after.date() - timedelta(days=8))

    def test_reference_replay_only_reads_restored_copy_and_retries_after_analyzer_failure(self):
        home = self.research_fixture()
        (self.root / "references.enabled").write_text("a" * 40)
        report = {"series": {}, "captures": 0}
        tmp = self.root / "tmp"
        snapshot = "b" * 64
        with patch.object(b, "restore_research", return_value=b.manifest(home, b.ROOTS)) as restore, \
                patch.object(b, "snapshot", return_value=snapshot), \
                patch.object(b, "reference_job", side_effect=[None, report]) as replay:
            first = b.research({}, False, tmp)
            self.assertEqual(first["snapshot"], snapshot)
            self.assertIsNone(first["reference_audit"])
            replay.assert_called_once_with("a" * 40, tmp / b.LAB.relative_to("/"))
            recovered = b.research(first, False, tmp)
            self.assertEqual(recovered["reference_audit"], report)
            self.assertEqual(b.research(recovered, False, tmp), recovered)
            self.assertEqual(restore.call_count, 2)
            self.assertEqual(replay.call_count, 2)

    def test_claim_removal_or_change_is_rejected(self):
        old = {"claim": "x"}
        b.protect_history(old, dict(claim="x", more="new"))
        for bad in ({}, dict(claim="y")):
            with self.assertRaises(b.Failure):
                b.protect_history(old, bad)

    def test_manifest_hashes_bytes_and_rejects_links_or_credentials(self):
        data = self.root / "archive"
        data.mkdir()
        (data / "file").write_bytes(b"abc")
        expected = {"archive/file": b.sha(b"abc")}
        self.assertEqual(b.manifest(self.root, [data]), expected)
        (data / "file").write_bytes(b"def")
        self.assertNotEqual(b.manifest(self.root, [data]), expected)
        link = data / "link"
        link.symlink_to("file")
        with self.assertRaises(b.Failure):
            b.manifest(self.root, [data])
        link.unlink()
        (data / ".env").touch()
        with self.assertRaises(b.Failure):
            b.manifest(self.root, [data])

    def test_locked_run_and_mixed_case_secret_are_rejected(self):
        data = self.root / "runs"
        data.mkdir()
        with (data / ".lock").open("wb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(b.Failure, "writer active"):
                b.manifest(self.root, [data])
        (data / ".ENV.Local").touch()
        with self.assertRaisesRegex(b.Failure, "credential"):
            b.manifest(self.root, [data])

    def export(self, extra=(), link=None, missing=None):
        code = b"fixture"
        version = b.sha(code)
        entries = [("collect.py", code), (f"versions/{version}.py", code),
                   ("xnys.txt", b"calendar"), ("quantlab-eodhd.timer", b"timer"),
                   ("quantlab-eodhd.service", b"service"),
                   ("weeks/2026-12-12/started.json", b'{"started":"2026-12-12T15:00:00Z"}'),
                   ("weeks/2026-12-12/receipt.json", json.dumps(
                       dict(code=version, completed="2026-12-12T15:01:00Z")).encode())]
        entries += [(f"calls/2026-12-12-{i:02}", json.dumps(
            dict(reserved=f"2026-12-12T15:00:{i*7:02}Z")).encode()) for i in range(6) if i != missing]
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w") as archive:
            for name, data in [*entries, *extra]:
                header = tarfile.TarInfo(name)
                header.size = len(data)
                if name == link:
                    header.type = tarfile.SYMTYPE
                    header.linkname = "../outside"
                archive.addfile(header, io.BytesIO(data))
        return out.getvalue()

    def inspect(self, data):
        (self.root / "xnys.txt").write_bytes(b"calendar")
        with patch.object(b, "TOOLS", self.root):
            return b.inspect_export(data, self.root / f"decoded-{len(list(self.root.iterdir()))}")

    def test_verifier_is_local_and_receives_no_token(self):
        _, through = self.inspect(self.export())
        self.assertEqual(through, "2026-12-12")
        cmd = self.run_command.call_args.args[0]
        self.assertIn(str(self.root / "collect.py"), cmd)
        self.assertIn("--verify", cmd)

    def test_rejects_unsafe_or_incomplete_export(self):
        for key in ("../outside", "eodhd_token", "collect.py"):
            with self.assertRaises(b.Failure):
                self.inspect(self.export([(key, b"x")]))
        with self.assertRaises(b.Failure):
            self.inspect(self.export(link="collect.py"))
        with self.assertRaises(b.Failure):
            self.inspect(self.export()[:-9000])
        self.assertFalse((self.root / "outside").exists())
        self.run_command.assert_not_called()

    def test_call_gap_and_unrelated_calls_are_rejected(self):
        with self.assertRaisesRegex(b.Failure, "invalid call history"):
            self.inspect(self.export(missing=2))
        retry = ("calls/2026-12-05-00", b'{"reserved":"2026-12-05T15:00:00Z"}')
        with self.assertRaisesRegex(b.Failure, "incomplete call history"):
            self.inspect(self.export(extra=[retry], missing=5))

    def test_rejects_preexisting_restore_directory(self):
        with self.assertRaisesRegex(b.Failure, "already exists"):
            b.inspect_export(self.export(), self.root)

    def test_historian_exception_requires_date_tag_and_bounded_count(self):
        def calls(day, count, tagged=True, extension=True):
            result = []
            for i in range(count):
                row = dict(reserved=f"{day}T{12 + i // 60:02}:{i % 60:02}:00Z")
                if tagged and i >= 18:
                    row["purpose"] = "historian_inception" if extension and i >= 33 else "historian_backfill"
                result.append((f"calls/{day}-{i:02}", json.dumps(row).encode()))
            return result

        self.inspect(self.export(extra=calls("2026-12-13", 33)))
        self.inspect(self.export(extra=calls("2026-12-13", 60)))
        for invalid in (calls("2026-12-13", 61), calls("2026-12-13", 34, extension=False),
                        calls("2026-12-13", 19, False),
                        calls("2026-12-14", 19)):
            with self.assertRaisesRegex(b.Failure, "invalid call history"):
                self.inspect(self.export(extra=invalid))

    def test_preflight_requires_all_pinned_inputs_but_allows_progress(self):
        import audit_history

        lab = self.root.resolve() / ".quantlab"
        paths = ["providers/eodhd/historical/a/plan.json", "history/snapshots/id", "history/objects/id"]
        pins = {".quantlab/" + path: b.sha(b"pinned") for path in paths}
        for name in paths:
            (lab / name).parent.mkdir(parents=True)
            (lab / name).write_bytes(b"pinned")
        (lab / "history/objects/new").write_bytes(b"extra")
        audit_history.verify_pins(lab, dict(authority=pins))
        with self.assertRaises(b.Failure):
            audit_history.verify_pins(lab, dict(authority={}))
        for name in paths:
            (lab / name).unlink()
            with self.assertRaisesRegex(b.Failure, "historical file"):
                audit_history.verify_pins(lab, dict(authority=pins))
            (lab / name).write_bytes(b"pinned")

    def test_paid_reservations_restore_in_numeric_order_and_audit_offline(self):
        import audit_history

        day = "2026-12-14"
        policy = dict(tier="historian", starts=day, expires="2026-12-15", local_limit=200)
        start = datetime.fromisoformat(day + "T12:00:00+00:00")
        calls = []
        for i in range(200):
            stamp = (start + timedelta(seconds=i * 7)).isoformat()
            calls.append((f"calls/{day}-{i:02}", b.collect.reservation_bytes(stamp, policy)))
        data = self.export(extra=calls)
        (self.root / "xnys.txt").write_bytes(b"calendar")
        with patch.object(b, "TOOLS", self.root), patch.object(b, "restic", return_value=data):
            point = b.restored_evidence("id", b.sha(data), self.root / "restore")
        self.assertEqual(point["subscriptions"], {day: [policy]})
        self.assertNotEqual(point["replay_checksum"], b.replay_checksum(dict(point, subscriptions={})))
        paid = dict(point, history={name: point["history"][name] for name, _ in reversed(calls)})
        marker = dict(count=199, digest=hashlib.sha256(b"".join(
            hashlib.sha256(data).digest() for _, data in calls[:199])).hexdigest())
        ledger = audit_history.reservations(dict(paid, quota=marker))
        self.assertEqual(len(ledger), 200)
        for invalid in (dict(marker, count=True), dict(marker, count=201), dict(marker, digest="0" * 64)):
            with self.assertRaisesRegex(b.Failure, "quota checkpoint"):
                audit_history.reservations(dict(paid, quota=invalid))
        missing = dict(point["history"])
        del missing[calls[99][0]]
        with self.assertRaisesRegex(b.Failure, "slot gap"):
            audit_history.reservations(dict(point, history=missing))
        args = (ledger, stamp, "XLB", "1998-12-22", "2026-12-11")
        free = {b.sha(json.dumps(dict(reserved=stamp), indent=2).encode()): (day, 0)}
        with self.assertRaisesRegex(b.Failure, "reservation"):
            audit_history.match_attempt(free, *args[1:], policies=[policy])
        with self.assertRaisesRegex(b.Failure, "reservation"):
            audit_history.match_attempt(*args, policies=[dict(policy, local_limit=199)])
        audit_history.match_attempt(*args, policies=point["subscriptions"][day])
        with self.assertRaisesRegex(b.Failure, "reservation"):
            audit_history.match_attempt(*args, policies=[policy])
        for bad in (dict(policy, local_limit=199), dict(policy, expires=day)):
            row = json.dumps(dict(reserved=stamp, subscription=bad)).encode()
            with self.assertRaisesRegex(b.Failure, "invalid call history"):
                self.inspect(self.export(extra=[*calls[:-1], (calls[-1][0], row)]))
        for suffix in ("000", "099", "0500"):
            with self.assertRaisesRegex(b.Failure, "unexpected export member"):
                self.inspect(self.export(extra=[(f"calls/{day}-{suffix}", calls[0][1])]))

    def test_500_slot_policy_restores_after_legacy_reservations(self):
        day = "2026-12-14"
        legacy = dict(tier="historian", starts=day, expires="2026-12-15", local_limit=200)
        current = dict(legacy, policy_version=2, local_limit=500, max_batch=400)
        start = datetime.fromisoformat(day + "T12:00:00+00:00")
        calls = []
        for slot in range(500):
            stamp = (start + timedelta(seconds=7 * slot)).isoformat()
            policy = legacy if slot < 200 else current
            calls.append((f"calls/{day}-{slot:02}", b.collect.reservation_bytes(stamp, policy)))
        (self.root / "xnys.txt").write_bytes(b"calendar")
        data = self.export(extra=calls)
        with patch.object(b, "TOOLS", self.root), patch.object(b, "restic", return_value=data):
            point = b.restored_evidence("id", b.sha(data), self.root / "restore")
        self.assertEqual(point["subscriptions"], {day: [legacy, current]})
        self.assertEqual(point["history"][calls[-1][0]], b.sha(calls[-1][1]))
        downgraded = (calls[200][0], b.collect.reservation_bytes(
            (start + timedelta(seconds=7 * 200)).isoformat(), legacy))
        with self.assertRaisesRegex(b.Failure, "invalid call history"):
            self.inspect(self.export(extra=[*calls[:200], downgraded]))
        with self.assertRaisesRegex(b.Failure, "invalid call history"):
            self.inspect(self.export(extra=[*calls, (f"calls/{day}-500", calls[-1][1])]))

    def test_restore_mismatch_does_not_validate(self):
        with patch.object(b, "inventory", return_value=[]), \
                patch.object(b, "snapshot", return_value="id"), \
                patch.object(b, "inspect_export", return_value=({}, "week")), \
                patch.object(b, "restic", return_value=b"wrong"):
            self.run_command.return_value = b"original"
            with self.assertRaisesRegex(b.Failure, "hash mismatch"):
                b.collector({}, False, self.root)
        self.assertFalse((self.root / "collector.json").exists())

    def research_fixture(self):
        home = self.root / "home"
        lab = home / ".quantlab"
        authority = home / ".authority"
        recovery = lab / "recovery/v1"
        recovery.mkdir(parents=True)
        (recovery / "quantlab.bundle").write_bytes(b"code")
        (recovery / "uv.lock").write_bytes(b"lock")
        (lab / "runs").mkdir()
        (lab / "runs/prior with spaces").write_bytes(b"prior")
        authority.mkdir()
        (authority / "freeze.json").write_bytes(b"{}")
        self.enterContext(patch.multiple(b, HOME=home, LAB=lab, AUTHORITY=authority, ROOTS=(lab, authority)))
        self.enterContext(patch.object(b, "inventory", return_value=[]))
        self.enterContext(patch.object(b.shutil, "disk_usage", return_value=type("Disk", (), {"free": 9*b.GIB})))
        return home

    def test_truncated_cache_cannot_authorize_lost_history(self):
        home = self.research_fixture()
        old = b.manifest(home, b.ROOTS)
        prior = dict(snapshot="a"*64, digest=b.fingerprint(old), restored=b.stamp(),
                     authority=b.protected_files(old), files=len(old), protection_version=b.PROTECTION_VERSION)
        prior["research_checksum"] = b.research_checksum(prior)
        missing = ".quantlab/runs/prior with spaces"
        del prior["authority"][missing]
        (home / missing).unlink()
        with patch.object(b, "restore_research", return_value=old) as restore, \
                patch.object(b, "snapshot") as upload:
            with self.assertRaisesRegex(b.Failure, "saved history lost"):
                b.research(prior, False, self.root)
            restore.assert_called_once()
            upload.assert_not_called()

    def test_historical_evidence_is_append_only_without_pinning_staging_files(self):
        batch = ".quantlab/providers/eodhd/historical/pilot/"
        history = ".quantlab/history/"
        immutable = {batch + name: "hash" for name in (
            "plan.json", "SPY-eod.json.part", "delivery/receipt.json", "delivery/SPY-eod.json")}
        immutable.update({history + name: "hash" for name in (
            "snapshots/key", "inventories/id", "inception-run/SHA256SUMS", "inception-run/checks.json",
            "research/" + "a" * 64,
            "action-corrections/" + "f" * 64, "etf-qualification-run/SHA256SUMS", "etf-qualification-run/funds.json",
            "independent-closes-run/SHA256SUMS", "independent-closes-run/quotes.csv",
            "direction-review-test/SHA256SUMS", "direction-review-test/intervals.csv")})
        staged = {batch + name: "hash" for name in (
            ".lock", "tmp1", "tmp2/receipt.json", "delivery/.DS_Store")}
        staged[history + "inception-draft/checks.json"] = "draft"
        staged[history + "research/tmp123"] = "draft"
        staged[history + "action-corrections/tmp123"] = "draft"
        self.assertEqual(b.protected_files(immutable | staged), immutable)
        for name in immutable:
            with self.subTest(name=name), self.assertRaises(b.Failure):
                b.protect_history(immutable, b.protected_files(immutable | {name: "changed"}))

    def test_interrupted_batch_can_finish_but_cannot_replace_saved_response(self):
        home = self.research_fixture()
        batch = b.LAB / "providers/eodhd/historical/sector-xlb"
        batch.mkdir(parents=True)
        (batch / "plan.json").write_bytes(b"plan")
        price = batch / "XLB-eod.json.part"
        price.write_bytes(b"price response")
        pending = batch / "tmp"
        pending.mkdir()
        (pending / "receipt.json").write_bytes(b"unfinished")
        with patch.object(b, "restore_research", side_effect=lambda *a: b.manifest(home, b.ROOTS)), \
                patch.object(b, "snapshot", side_effect=["a" * 64, "b" * 64]) as upload:
            interrupted = b.research({}, False, self.root)
            self.assertIn(str(price.relative_to(home)), interrupted["authority"])
            price.write_bytes(b"changed")
            with self.assertRaisesRegex(b.Failure, "saved history lost"):
                b.research(interrupted, False, self.root)
            price.write_bytes(b"price response")
            (pending / "receipt.json").write_bytes(b"done")
            pending.rename(batch / "delivery")
            complete = b.research(interrupted, False, self.root)
            self.assertIn(str((batch / "delivery/receipt.json").relative_to(home)), complete["authority"])
            self.assertEqual(upload.call_count, 2)

    def test_upgrade_recovers_missing_delivery_from_prior_vault_before_upload(self):
        home = self.research_fixture()
        before = b.manifest(home, b.ROOTS)
        receipt = b.LAB / "providers/eodhd/historical/pilot/delivery/receipt.json"
        receipt.parent.mkdir(parents=True)
        receipt.write_bytes(b"original")
        old = b.manifest(home, b.ROOTS)
        prior = dict(snapshot="a"*64, digest=b.fingerprint(old), restored=b.stamp(),
                     authority=b.protected_files(before), files=len(old))
        prior["research_checksum"] = b.fingerprint(prior)
        receipt.unlink()
        with patch.object(b, "restore_research", return_value=old) as restore, patch.object(b, "snapshot") as upload:
            with self.assertRaisesRegex(b.Failure, "saved history lost"):
                b.research(prior, False, self.root)
            restore.assert_called_once()
            upload.assert_not_called()
            receipt.write_bytes(b"original")
            upload.return_value = prior["snapshot"]
            updated = b.research(prior, False, self.root)
            self.assertEqual(updated["protection_version"], b.PROTECTION_VERSION)
            self.assertEqual(updated["authority"], b.protected_files(old))
            self.assertEqual(b.research(updated, False, self.root), updated)
            self.assertEqual(restore.call_count, 2)
            receipt.write_bytes(b"changed")
            with self.assertRaisesRegex(b.Failure, "saved history lost"):
                b.research(updated, False, self.root)
            upload.assert_called_once()

    def test_v2_upgrade_detects_lost_research_receipt_before_upload(self):
        home = self.research_fixture()
        before = b.protected_files(b.manifest(home, b.ROOTS))
        path = b.LAB / "history/research" / ("a" * 64)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"study")
        old = b.manifest(home, b.ROOTS)
        prior = dict(snapshot="a"*64, digest=b.fingerprint(old), restored=b.stamp(),
                     authority=before, files=len(old), protection_version=2)
        prior["research_checksum"] = b.research_checksum(prior)
        path.unlink()
        with patch.object(b, "restore_research", return_value=old) as restore, patch.object(b, "snapshot") as upload:
            with self.assertRaisesRegex(b.Failure, "saved history lost"):
                b.research(prior, False, self.root)
            restore.assert_called_once()
            upload.assert_not_called()

    def test_upgrade_keeps_existing_research_receipts_even_when_files_are_unchanged(self):
        home = self.research_fixture()
        before = b.protected_files(b.manifest(home, b.ROOTS))
        path = b.LAB / "history/research" / ("b" * 64)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"original")
        old = b.manifest(home, b.ROOTS)
        prior = dict(snapshot="a"*64, digest=b.fingerprint(old), restored=b.stamp(),
                     authority=before, files=len(old), protection_version=2)
        prior["research_checksum"] = b.research_checksum(prior)
        with patch.object(b, "restore_research", return_value=old) as restore:
            updated = b.research(prior, False, self.root)
            self.assertEqual(updated["snapshot"], prior["snapshot"])
            self.assertEqual(updated["authority"], b.protected_files(old))
            self.assertEqual(updated["authority"][str(path.relative_to(home))], b.sha(b"original"))
            self.assertEqual(updated["protection_version"], b.PROTECTION_VERSION)
            self.assertEqual(b.research(updated, False, self.root), updated)
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(b.Failure, "saved history lost"):
                b.research(updated, False, self.root)
            restore.assert_called_once()
            self.run_command.assert_not_called()

    def test_legacy_research_checkpoint_reverified_once_without_upload(self):
        home = self.research_fixture()
        old = b.manifest(home, b.ROOTS)
        prior = dict(snapshot="a"*64, digest=b.fingerprint(old), restored=b.stamp(),
                     authority=b.protected_files(old), files=len(old))
        with patch.object(b, "restore_research", return_value=old) as restore:
            updated = b.research(prior, False, self.root)
            self.assertEqual(updated["research_checksum"], b.research_checksum(updated))
            self.assertEqual(b.research(updated, False, self.root), updated)
            restore.assert_called_once()
            self.run_command.assert_not_called()

    def test_source_changes_during_upload_fail_without_including_late_file(self):
        home = self.research_fixture()
        tmp = self.root / "verify"

        def snapshot(name, previous, rows, digest, args, data):
            self.assertIn("--files-from-raw", args)
            self.assertIn(os.fsencode(home / ".quantlab/runs/prior with spaces"), data.split(b"\0"))
            shutil.copytree(home, tmp / home.relative_to("/"))
            (home / ".quantlab/late").touch()
            self.assertNotIn(b"/late", data)
            return "b" * 64

        with patch.object(b, "snapshot", side_effect=snapshot), self.assertRaisesRegex(b.Failure, "source changed"):
            b.research({}, False, tmp)

    def test_wrong_research_bytes_reject_pending_id(self):
        home = self.research_fixture()
        tmp = self.root / "verify"
        restored = tmp / home.relative_to("/")
        shutil.copytree(home, restored)
        (restored / ".authority/freeze.json").write_bytes(b"corrupt")
        with patch.object(b, "snapshot", return_value="bad"), self.assertRaisesRegex(b.Failure, "hash mismatch"):
            b.research({}, False, tmp)
        self.assertEqual(json.loads((self.root / "research.pending").read_bytes()), {"rejected": "bad"})

    def test_failed_job_preserves_checkpoint_and_other_job_runs(self):
        self.research_fixture()
        checkpoint = self.root / "collector.json"
        original = dict(snapshot="a" * 64, digest="d", history={"x": "y"})
        checkpoint.write_text(json.dumps(original))
        result = dict(snapshot="b" * 64, digest="e", files=4, restored=b.stamp(), authority={"x": "z"})
        with patch.object(sys, "argv", ["backup"]), redirect_stdout(io.StringIO()), \
                patch.object(b, "collector", side_effect=OSError("private path")), \
                patch.object(b, "research", return_value=result):
            self.assertEqual(b.main(), 1)
        status = json.loads((self.root / "status.json").read_bytes())
        self.assertEqual(status["collector"]["last_verified"], original["snapshot"])
        self.assertEqual(status["collector"]["error"], "OSError")
        self.assertEqual(json.loads(checkpoint.read_bytes()), original)
        self.assertTrue(status["research"]["ok"])

    def test_no_secret_is_in_restic_args(self):
        b.restic("research", "snapshots")
        argv = self.run_command.call_args.args[0]
        self.assertIn("--password-command", argv)
        self.assertIn("StrictHostKeyChecking=yes", " ".join(argv))
        self.assertNotIn("RESTIC_PASSWORD", b.ENV)


if __name__ == "__main__":
    unittest.main()
