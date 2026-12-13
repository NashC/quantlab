"""Offline restore drills. All inputs and credentials are disposable fixtures."""
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import backup as b

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import collect as c
import daily
import daily_audit
import actions
from test_daily import DailyFixture


class DailyBackupTests(DailyFixture):
    def setUp(self):
        super().setUp()
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(b, TOOLS=SOURCE, BASE=self.work))
        self.clock = datetime(2026, 1, 3, 14, tzinfo=UTC)
        self.assertEqual(c.collect(self.root), "collected")
        self.clock = datetime(2026, 1, 5, 23, 15, tzinfo=UTC)
        self.days.mkdir()
        (self.root / "daily-index").mkdir()
        (self.root / "daily-start.txt").write_bytes(b"2026-01-03\n")
        (self.root / "versions").mkdir()
        for name in b.DAILY_DEPLOYMENT | {"xnys.txt", "quantlab-eodhd.timer", "quantlab-eodhd.service"}:
            if not (self.root / name).exists():
                shutil.copyfile(SOURCE / name, self.root / name)
        for name, digest in daily_audit.fingerprints().items():
            shutil.copyfile(SOURCE / name, self.root / "versions" / f"{digest}.py")

    def reply(self, symbol, kind, first, through, key):
        if kind == "div":
            return 200, None, b'[{"date":"2025-12-01","currency":"USD","unadjustedValue":1}]'
        if kind == "splits":
            return 200, None, b"[]"
        return super().reply(symbol, kind, first, through, key)

    def export(self):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as archive:
            for path in sorted(self.root.iterdir()):
                if path.name != ".lock":
                    archive.add(path, arcname=path.name)
        return out.getvalue()

    def inspect(self):
        with tempfile.TemporaryDirectory(dir=self.work) as tmp:
            summary = {}
            history, week = b.inspect_export(self.export(), Path(tmp) / "restore", daily=summary)
        self.assertEqual(week, "2026-01-03")
        return history, summary

    def activate_actions(self):
        for name in b.ACTION_DEPLOYMENT:
            shutil.copyfile(SOURCE / name, self.root / name)
        sha = b.sha((SOURCE / "actions.py").read_bytes())
        shutil.copyfile(SOURCE / "actions.py", self.root / "versions" / f"{sha}.py")
        self.clock = self.clock.replace(hour=21)
        self.assertEqual(actions.prepare(self.root)["next_symbol"], "IEF")
        self.clock = self.clock.replace(hour=23)

    def test_supplemental_restore_checks_and_history(self):
        self.activate_actions()
        daily.run(self.root)
        self.advance(240)
        actions.run(self.root)
        history, summary = self.inspect()
        self.assertEqual(summary["actions"]["completed"], {"2026-01-05": "IEF"})
        name = "actions/2026-01-05/IEF-div.json"
        self.assertIn(name, history)
        (self.root / name).write_bytes(b"[]")
        with self.assertRaises(b.Failure):
            self.inspect()

    def test_first_session_and_interrupted_attempts(self):
        prior, summary = self.inspect()
        self.assertEqual(summary["start"], "2026-01-03")
        self.assertIsNone(summary["latest"])
        self.assertEqual(summary["verified"], 0)
        self.assertEqual(summary["missed"][0], "2026-01-05")
        self.assertIn("daily-start.txt", prior)
        self.request.side_effect = OSError
        with self.assertRaises(c.Reject):
            daily.run(self.root)
        (self.days / "2026-01-06").mkdir()
        current, summary = self.inspect()
        b.protect_history(prior, current)
        self.assertEqual(summary["failed"], ["2026-01-05"])
        self.assertEqual(summary["incomplete"], ["2026-01-06"])
        self.assertEqual(summary["missed"][0], "2026-01-07")
        with self.assertRaises(b.Failure):
            b.protect_history(current, prior)

    def test_quota_cannot_revert_to_a_valid_earlier_prefix(self):
        first = c.read(self.root / ".quota.json")
        daily.run(self.root)
        current = c.read(self.root / ".quota.json")
        b.protect_quota(dict(quota=first), self.root)
        (self.root / ".quota.json").write_text(json.dumps(first))
        with self.assertRaisesRegex(b.Failure, "checkpoint rolled back"):
            b.protect_quota(dict(quota=current), self.root)
        cooldown = dict(first, retry_at="2026-01-03T16:00:00+00:00")
        with self.assertRaisesRegex(b.Failure, "cooldown rolled back"):
            b.protect_quota(dict(quota=cooldown), self.root)

    def test_tampering_and_unexpected_files_are_rejected(self):
        daily.run(self.root)
        directory = self.days / "2026-01-05"
        for member, value in [
            (directory / "QQQ-eod.json", b"[]"),
            (directory / "QQQ-div.json", b"[]"),
            (directory / "receipt.json", bytes((8 << 20) + 1)),
            (self.root / "daily-index/2026-01-05.json", None),
            (self.root / "daily-start.txt", b"2026-01-06\n"),
            (self.root / ".quota.json", None),
            (self.root / "quantlab-eodhd-daily.timer", None),
            (self.root / "eodhd_token", b"test"),
        ]:
            with self.subTest(member=member.name):
                prior = member.read_bytes() if member.exists() else None
                self.replace(member, value)
                with self.assertRaises(b.Failure):
                    self.inspect()
                self.replace(member, prior)

    @staticmethod
    def replace(member, value):
        if value is None:
            member.unlink()
        else:
            member.write_bytes(value)

    def test_historical_collector_is_evidence_never_executed(self):
        daily.run(self.root)
        directory = self.days / "2026-01-05"
        payload = b"raise SystemExit('must never run')"
        digest = b.sha(payload)
        (self.root / "daily.py").write_bytes(payload)
        historical = self.root / "versions" / f"{digest}.py"
        historical.write_bytes(payload)
        receipt = directory / "receipt.json"
        meta = c.read(receipt)
        meta["code"]["daily.py"] = digest
        receipt.write_bytes(json.dumps(meta).encode())
        (self.root / "daily-index/2026-01-05.json").write_bytes(
            json.dumps(daily_audit._evidence(directory)).encode())
        history, summary = self.inspect()
        self.assertEqual(summary["verified"], 1)
        self.assertEqual(summary["latest"], "2026-01-05")
        self.assertIn("daily-index/2026-01-05.json", history)
        self.assertIn("days/2026-01-05/receipt.json", history)
        shutil.copyfile(SOURCE / "daily.py", self.root / "daily.py")
        historical.unlink()
        with self.assertRaisesRegex(b.Failure, "historical daily code"):
            self.inspect()

    @unittest.skipUnless(shutil.which("restic"), "optional local Restic binary")
    def test_encrypted_round_trip_and_review(self):
        self.activate_actions()
        daily.run(self.root)
        self.advance(240)
        actions.run(self.root)
        self.clock += c.DAY

        def revised(symbol, *args):
            status, delay, raw = self.reply(symbol, *args)
            if symbol == "GLD":
                rows = json.loads(raw)
                rows[-3]["volume"] += 1
                raw = json.dumps(rows).encode()
            return status, delay, raw

        self.request.side_effect = revised
        self.assertEqual(daily.run(self.root), "review")
        export = self.export()
        self.assertNotIn(self.secret, export)
        pwd = self.work / "test-password"
        pwd.write_text(os.urandom(32).hex())
        repo = self.work / "test-repo"
        restic = [shutil.which("restic"), "--no-cache", "-r", str(repo), "--password-file", str(pwd)]
        run = b.run
        run([*restic, "init"])

        def local(command, **kwargs):
            if command[:len(b.SSH)] == b.SSH:
                return export
            if command[0] == b.RESTIC:
                self.assertIn(command[5], ("snapshots", "backup", "dump"))
                return run([*restic, *command[5:]], **kwargs)
            self.assertEqual(command[0], sys.executable)
            return run(command, **kwargs)

        with patch.object(b, "run", side_effect=local):
            result = b.collector({}, False, self.work)
        self.assertEqual(result["digest"], b.sha(export))
        self.assertEqual(result["daily"]["verified"], 2)
        self.assertEqual(result["daily"]["actions"]["completed"], {"2026-01-05": "IEF"})
        self.assertEqual(result["daily"]["review"], {"2026-01-06": ["GLD-eod.json"]})
        self.assertEqual(result["daily"]["latest"], "2026-01-06")
        # A damaged local cache cannot silently remove a verified review.
        result["daily"]["review"].clear()
        with patch.object(b, "run", side_effect=local):
            updated = b.collector(result, False, self.work)
            self.assertEqual(updated["daily"]["review"], {"2026-01-06": ["GLD-eod.json"]})
            self.assertEqual(updated["snapshot"], result["snapshot"])
            self.assertEqual(updated["replay_checksum"], b.replay_checksum(updated))
            stale = dict(updated, digest="0" * 64)
            with self.assertRaisesRegex(b.Failure, "tag mismatch"):
                b.collector(stale, False, self.work)
        run([*restic, "check", "--read-data"])


if __name__ == "__main__":
    unittest.main()
