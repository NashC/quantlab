"""Wake the existing scheduled writer when a transient gate clears. Never dispatch directly."""
import argparse
import json
import os
import plistlib
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

BASE = Path.home() / "Library/Application Support/QuantLab/HistorianResume"
RELEASE = BASE / "daily-2026-12-16-v3"
DAILY = "local.quantlab.historian-daily"
LABEL = DAILY + "-wake"
AGENTS = Path.home() / "Library/LaunchAgents"
SCRIPT = BASE / "historian_wake.py"
PYTHON = BASE.parent / "HistoryTools/bin/python"

if __name__ == "__main__":
    sys.path.insert(0, str(RELEASE))
    if sys.flags.no_site:
        sys.path.append(str(PYTHON.parents[1] / "lib" /
                            f"python{sys.version_info.major}.{sys.version_info.minor}/site-packages"))

from quantlab import historian_daily as daily


def candidate(checkpoint, clock):
    if not isinstance(checkpoint, dict) or not daily.window(clock) or checkpoint.get("in_flight"):
        return False
    start = clock.replace(hour=0, minute=0, second=0, microsecond=0)
    if (checkpoint.get("starts") != start.isoformat()
            or checkpoint.get("ends") != (start + timedelta(hours=20)).isoformat()
            or checkpoint.get("vintage") != str(daily.VINTAGE)
            or type(checkpoint.get("requested")) is not int
            or not 0 <= checkpoint["requested"] < daily.LIMIT):
        return False
    state, reason = checkpoint.get("state"), checkpoint.get("reason_code")
    try:
        updated = datetime.fromisoformat(checkpoint.get("updated"))
    except (TypeError, ValueError):
        return False
    if updated.utcoffset() != timedelta(0) or not start <= updated <= clock:
        return False
    if (state, reason) == ("waiting", "backup_wait"):
        return checkpoint.get("phase") == "readiness"
    if state != "unavailable" or clock - updated < timedelta(minutes=2):
        return False
    return (checkpoint.get("phase") == "probe" and reason in {"ssh_connection_failed", "ssh_timeout"}
            or checkpoint.get("phase") == "dispatch" and reason == "usage_lookup_transport"
            and checkpoint.get("group_reserved_units") == 0)


def check(clock, apply=False):
    path = BASE / f"{clock.date()}.json"
    if not path.is_file() or path.is_symlink() or (BASE / "daily.finished").exists():
        return "inactive"
    # Read the atomic checkpoint without competing for the daily writer lock.
    original = path.read_bytes()
    if not candidate(json.loads(original), clock):
        return "inactive"
    try:
        daily.resume.ensure_ready(clock)
    except (ValueError, OSError, KeyError, TypeError):
        return "gated"
    if path.read_bytes() != original or (BASE / "daily.finished").exists():
        return "changed"
    # launchd coalesces races with the normal schedule. Never use -k. The
    # canonical worker re-reads all gates, window and checkpoint under lock.
    if apply:
        job = f"gui/{os.getuid()}/{DAILY}"
        status = subprocess.check_output(["/bin/launchctl", "print", job], text=True, timeout=5)
        if "\n\tstate = not running\n" not in status or "\n\tactive count = 0\n" not in status:
            return "busy"
        if (AGENTS / (DAILY + ".plist")).read_bytes() != (RELEASE / "daily.plist").read_bytes():
            return "changed"
        if path.read_bytes() != original:
            return "changed"
        subprocess.run(["/bin/launchctl", "kickstart", job], check=True, timeout=10)
        return "requested"
    return "ready"


def install():
    if BASE.resolve() != BASE or BASE.stat().st_mode & 0o077:
        raise SystemExit("Check private resume directory")
    if (AGENTS / (DAILY + ".plist")).read_bytes() != (RELEASE / "daily.plist").read_bytes():
        raise SystemExit("Check installed daily release")
    plist = AGENTS / (LABEL + ".plist")
    config = dict(Label=LABEL, ProcessType="Background", Umask=0o077, StartInterval=60,
                  WatchPaths=[str(BASE.parent / "Backup/status.json")], ThrottleInterval=30,
                  ProgramArguments=[str(PYTHON), "-I", "-S", "-B", str(SCRIPT), "--wake"],
                  StandardErrorPath=str(BASE / "wake-errors.log"))
    for path, content in [(SCRIPT, Path(__file__).read_bytes()), (plist, plistlib.dumps(config))]:
        with path.open("xb") as stream:
            stream.write(content)
    subprocess.run(["/bin/launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], check=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--wake", action="store_true")
    mode.add_argument("--install", action="store_true")
    args = parser.parse_args()
    if args.install:
        install()
    else:
        print(check(datetime.now(UTC), args.wake))
