"""Exercise the actual installer transaction with launchctl and Pi calls mocked."""
import fcntl
import plistlib
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.release = self.root / "daily-2026-12-16-v3"
        self.release.mkdir()
        self.plist = self.root / "active.plist"
        self.label = "local.quantlab.historian-daily"
        def content(directory):
            return plistlib.dumps(dict(Label=self.label, StandardErrorPath=str(directory/"errors.log"),
                                       ProgramArguments=["/usr/bin/caffeinate", "-i", sys.executable,
                                                         "-I", "-S", "-B", str(directory/"quantlab/historian_daily.py")],
                                       StartCalendarInterval=[dict(Minute=m) for m in (0,10,20,42,52)]))
        self.old = content(self.root / "daily-2026-12-15-v2")
        self.new = content(self.release)
        self.plist.write_bytes(self.old)
        self.plist.chmod(0o600)
        (self.release/"daily.plist").write_bytes(self.new)
        script = Path(__file__).resolve().parents[1] / "collector/install-historian-daily-mac.sh"
        self.code = compile(script.read_text().split("<<'PY'")[-1].split("\nPY\n")[0], str(script), "exec")
        self.calls = []
        self.busy = False
        self.fail = None

    def command(self, args, **kwargs):
        command = args[1] if args[0] == "/bin/launchctl" else args[-1]
        self.calls.append(command)
        if command == self.fail:
            self.fail = None
            raise subprocess.CalledProcessError(1, args)
        status = "\tactive count = 0\n\tstate = not running\n\tprogram = /usr/bin/caffeinate"
        return subprocess.CompletedProcess(args, 0, stdout="running" if self.busy else status)

    def upgrade(self):
        scope = {}
        with ExitStack() as stack:
            stack.enter_context(patch.object(sys, "argv", ["-", str(self.release), str(self.plist), self.label]))
            stack.enter_context(patch.object(subprocess, "run", side_effect=self.command))
            try:
                exec(self.code, scope)
            finally:
                if "lock" in scope:
                    scope["lock"].close()

    def test_busy_worker_and_lock_prevent_switch(self):
        self.busy = True
        with self.assertRaisesRegex(SystemExit, "idle"):
            self.upgrade()
        with (self.root/"daily.lock").open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                self.upgrade()
        self.assertEqual(self.calls, ["print"])
        self.assertEqual(self.plist.read_bytes(), self.old)

    def test_probe_failure_and_rollback(self):
        self.fail = "--probe"
        with self.assertRaises(subprocess.CalledProcessError):
            self.upgrade()
        self.assertNotIn("bootout", self.calls)
        self.fail = "bootstrap"
        with self.assertRaises(subprocess.CalledProcessError):
            self.upgrade()
        self.assertEqual(self.calls[-3:], ["bootout", "bootstrap", "bootstrap"])
        self.assertEqual(self.plist.read_bytes(), self.old)
        self.upgrade()
        self.assertEqual(self.plist.read_bytes(), self.new)
        self.assertEqual((self.release/"previous-daily.plist").read_bytes(), self.old)
