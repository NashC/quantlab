"""No vault, network or provider requests."""
import fcntl
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import backup


class CatchUpTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(backup, "BASE", self.root))
        self.enterContext(patch.object(sys, "argv", ["backup"]))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.status = {
            "collector": dict(ok=True, checked="2026-12-16T16:13:23+00:00"),
            "research": dict(ok=True, checked="2026-12-16T16:50:45+00:00"),
        }

    def test_december_16_boundary_and_midnight(self):
        self.assertTrue(backup.catch_up_due(self.status, datetime(2026, 12, 16, 16, 51, tzinfo=UTC)))
        self.status["collector"]["checked"] = "2026-12-16T16:35:00+00:00"
        self.assertFalse(backup.catch_up_due(self.status, datetime(2026, 12, 16, 17, 34, tzinfo=UTC)))
        for value in self.status.values():
            value["checked"] = "2026-12-16T23:35:00+00:00"
        self.assertFalse(backup.catch_up_due(self.status, datetime(2026, 12, 17, 0, 0, tzinfo=UTC)))
        self.assertTrue(backup.catch_up_due(self.status, datetime(2026, 12, 17, 0, 35, tzinfo=UTC)))

    def test_no_retry_of_failure_or_pending(self):
        self.status["research"] = dict(ok=False, pending=True)
        with patch.object(backup, "backup_pass", return_value=self.status) as run:
            self.assertEqual(backup.main(), 1)
            run.assert_called_once_with(False)

    def test_single_extra_pass_under_lock_even_if_still_stale(self):
        for value in self.status.values():
            value["checked"] = "2000-01-01T00:00:00+00:00"

        def run(verify):
            with (self.root / "backup.lock").open("a") as competing:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(competing, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return self.status

        with patch.object(backup, "backup_pass", side_effect=run) as work:
            self.assertEqual(backup.main(), 0)
            self.assertEqual(work.call_count, 2)
        self.assertEqual(json.loads(self.output.getvalue()), self.status)

    def test_catch_up_failure_replaces_older_success(self):
        for value in self.status.values():
            value["checked"] = "2000-01-01T00:00:00+00:00"
        failed = dict(self.status, collector=dict(ok=False, error="snapshot mismatch"))
        with patch.object(backup, "backup_pass", side_effect=[self.status, failed]):
            self.assertEqual(backup.main(), 1)
        self.assertEqual(json.loads(self.output.getvalue()), failed)

    def test_pending_or_overdue_never_triggers_an_extra_pass(self):
        for flag in ("pending", "overdue"):
            status = dict(self.status, collector=dict(self.status["collector"], **{flag: True}))
            self.assertFalse(backup.catch_up_due(status, datetime(2026, 12, 16, 16, 51, tzinfo=UTC)))

    def test_lock_covers_snapshot_and_restore_and_releases_on_error(self):
        path = self.root / "providers/eodhd/world/.lock"
        path.parent.mkdir(parents=True)
        with patch.object(backup, "LAB", self.root), path.open("a") as writer:
            with backup.world_read_lock():
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(backup.Failure, "writer active"):
                backup.research({}, False, self.root)
            fcntl.flock(writer, fcntl.LOCK_UN)
            with patch.object(backup, "research_snapshot", side_effect=backup.Failure("restore failed")):
                with self.assertRaisesRegex(backup.Failure, "restore failed"):
                    backup.research({}, False, self.root)
            fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
