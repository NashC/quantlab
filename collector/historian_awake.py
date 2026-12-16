"""Read-only AC sleep guard for the scheduled Mac Historian, with no dispatch authority."""
import argparse
import json
import os
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

BASE = Path.home() / "Library/Application Support/QuantLab/HistorianResume"
DAILY = "local.quantlab.historian-daily"
STATES = {"waiting", "checking", "paused", "unavailable", "auditing", "audited",
          "saved", "downloading", "awaiting_restore"}


def eligible(now, base):
    day = now.date()
    if not date(2026, 12, 15) <= day < date(2027, 1, 10) or now.hour >= 20:
        return "outside_term_or_window"
    if base.resolve() != base or base.stat().st_mode & 0o077:
        return "unsafe_directory"
    if (base / "daily.finished").exists():
        return "finished"
    path = base / f"{day}.json"
    if path.is_symlink():
        return "invalid_checkpoint"
    if path.exists():
        info = json.loads(path.read_bytes())
        if (not isinstance(info, dict) or info.get("vintage") != "2026-12-13"
                or info.get("starts") != f"{day}T00:00:00+00:00"
                or info.get("ends") != f"{day}T20:00:00+00:00"
                or type(info.get("requested")) is not int or info["requested"] < 0):
            return "invalid_checkpoint"
        if info["requested"] >= 54000 or info.get("state") not in STATES:
            return "terminal_or_unknown"
    return "eligible"


def check():
    now = datetime.now(UTC)
    try:
        result = eligible(now, BASE)
        if result != "eligible":
            return result, 0
        power = subprocess.check_output(["/usr/bin/pmset", "-g", "batt"], text=True, timeout=5)
        if (power.splitlines()[:1] != ["Now drawing from 'AC Power'"]
                or "discharging" in power.lower() or "battery power" in power.lower()):
            return "battery_or_discharging", 0
        job = f"gui/{os.getuid()}/{DAILY}"
        if subprocess.run(["/bin/launchctl", "print", job], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=5).returncode:
            return "daily_not_loaded", 0
        end = now.replace(hour=20, minute=0, second=0, microsecond=0)
        return "eligible", max(0, int((end - datetime.now(UTC)).total_seconds()))
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return "readiness_unknown", 0


def protect():
    # Bound orphan lifetime independently of launchd. No display or battery assertion.
    started = datetime.now(UTC).date()
    _, seconds = check()
    if seconds:
        with subprocess.Popen(["/usr/bin/caffeinate", "-s", "-t", str(seconds),
                               "-w", str(os.getpid())]) as assertion:
            try:
                while True:
                    try:
                        return assertion.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        if datetime.now(UTC).date() != started or not check()[1]:
                            return 0
            finally:
                if assertion.poll() is None:
                    assertion.terminate()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protect", action="store_true")
    if parser.parse_args().protect:
        raise SystemExit(protect())
    reason, seconds = check()
    print(json.dumps(dict(reason=reason, max_seconds=seconds)))
