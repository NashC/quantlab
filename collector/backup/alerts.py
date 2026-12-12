"""Local QuantLab failure monitor, independent of the hourly backup job."""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup

BASE = backup.BASE
MESSAGES = {
    "quality": "Data quality check unavailable. Check the primary reference and quality.json.",
    "investigate": "Price, action, coverage or decision discrepancy. Inspect quality.json.",
    "review": "Data revisions, volume, payouts or reference coverage need review. See quality.json.",
    "timer": "Pi collection timer disabled or unhealthy.",
    "service": "Pi collection service failed. Check its journal.",
    "pi": "Cannot check the Pi. Check network and SSH.",
    "week": "Weekly collection unconfirmed. Inspect Pi receipts.",
    "agent": "Mac backup job unavailable. Check LaunchAgents.",
    "status": "Backup status missing or invalid.",
    "collector": "Pi archive backup failed. Check status.json.",
    "research": "Research backup failed. Check status.json.",
    "collector_late": "Pi archive backup stalled or stale.",
    "research_late": "Research backup stalled or stale.",
}
PROBE = ("/usr/bin/systemctl show --no-pager "
         "--property=Id,LoadState,ActiveState,UnitFileState,Result "
         "quantlab-eodhd.timer quantlab-eodhd.service")
SCRIPT = b'''on run argv
    display notification (item 1 of argv) with title "QuantLab" subtitle (item 2 of argv)
end run
'''


def pi_issues():
    try:
        output = backup.run([*backup.SSH, backup.HOST, PROBE], timeout=25).decode()
        units = {}
        for block in output.strip().split("\n\n"):
            unit = dict(line.split("=", 1) for line in block.splitlines())
            units[unit["Id"]] = unit
        timer = units["quantlab-eodhd.timer"]
        service = units["quantlab-eodhd.service"]
        issues = set()
        if (timer["LoadState"] != "loaded" or timer["ActiveState"] != "active"
                or timer["UnitFileState"] != "enabled" or timer["Result"] != "success"):
            issues.add("timer")
        # A successful oneshot normally sits inactive between runs.
        if (service["LoadState"] != "loaded" or service["ActiveState"] == "failed"
                or service["Result"] != "success"):
            issues.add("service")
        return issues
    except (backup.Failure, subprocess.TimeoutExpired, OSError, KeyError, ValueError):
        return {"pi"}


def age(now, value):
    checked = datetime.fromisoformat(value)
    if checked.tzinfo is None or checked > now + timedelta(minutes=5):
        raise ValueError("invalid timestamp")
    return now - checked


def expected_week(checked):
    # Allow the Saturday oneshot its 20-minute timeout plus scheduling margin.
    local = checked.astimezone(ZoneInfo("America/New_York"))
    saturday = local.date() - timedelta(days=(local.weekday() - 5) % 7)
    if local.weekday() == 5 and (local.hour, local.minute) < (9, 30):
        saturday -= timedelta(weeks=1)
    return saturday


def quality_issue(job):
    quality = job.get("quality", {})
    if quality.get("ok") is not True or quality.get("week") != job["through"]:
        return "quality"
    if quality.get("status") == "CLEAR":
        return None
    if quality.get("status") not in ("REVIEW", "INVESTIGATE") or not quality.get("incident"):
        return "quality"
    return quality["status"].lower()


def backup_issues(now, metadata=None):
    issues = set()
    try:
        backup.run(["/bin/launchctl", "print", f"gui/{os.getuid()}/local.quantlab.backup"],
                   timeout=10)
    except (backup.Failure, subprocess.TimeoutExpired, OSError):
        issues.add("agent")
    try:
        path = BASE / "status.json"
        status = json.loads(path.read_bytes())
        modified = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except (OSError, ValueError):
        return issues | {"status"}
    for name in ("collector", "research"):
        try:
            job = status[name]
            if job.get("pending") is True:
                if now - modified > timedelta(minutes=45) or modified > now + timedelta(minutes=5):
                    issues.add(name + "_late")
                continue
            if age(now, job["checked"]) > timedelta(minutes=100):
                issues.add(name + "_late")
            if job["ok"] is False:
                issues.add(name)
            elif job["ok"] is not True:
                issues.add("status")
            elif name == "collector":
                through = date.fromisoformat(job["through"])
                if job.get("overdue") or through < expected_week(datetime.fromisoformat(job["checked"])):
                    issues.add("week")
                if issue := quality_issue(job):
                    issues.add(issue)
                    if metadata is not None and issue in {"review", "investigate"}:
                        metadata["incident"] = job["quality"]["incident"]
        except (KeyError, ValueError, TypeError, AttributeError):
            issues.add("status")
    return issues


def notify(subtitle, message):
    # Pass fixed labels as arguments. Never interpolate logs into AppleScript.
    backup.run(["/usr/bin/osascript", "-", message, subtitle], data=SCRIPT, timeout=15)


def check(now, *, retry=False):
    metadata = {}
    issues = backup_issues(now, metadata) | pi_issues()
    # At login or wake, launchd can start both jobs before Wi-Fi is up.
    if retry and issues.intersection({"pi", "agent", "status", "collector_late", "research_late"}):
        time.sleep(30)
        now = datetime.now(UTC)
        metadata.clear()
        issues = backup_issues(now, metadata) | pi_issues()
    # A new quality incident can arrive before the previous reminder expires.
    incident = metadata.get("incident")
    path = BASE / "alerts.json"
    previous = {}
    try:
        previous = json.loads(path.read_bytes())
        sent = {key: previous["sent"][key] for key in issues
                if key in previous["sent"] and age(now, previous["sent"][key]) < timedelta(days=1)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        sent, previous = {}, {}
    if incident:
        if previous.get("incident") != incident:
            sent.pop("review", None)
            sent.pop("investigate", None)
        elif "review" in issues and "review" in previous.get("sent", {}):
            # Routine review notices are once per finding, not a daily service failure.
            sent["review"] = previous["sent"]["review"]
    due = sorted(issues - sent.keys())
    stamp = now.isoformat(timespec="seconds")
    if due:
        try:
            notify("Data review" if due == ["review"] else "Action needed", " ".join(MESSAGES[key] for key in due))
        except (OSError, subprocess.TimeoutExpired, backup.Failure):
            pass  # The next run retries. The independent check can see unsent issues.
        else:
            sent.update(dict.fromkeys(due, stamp))
    backup.save(path, dict(checked=stamp, issues=sorted(issues), sent=sent, incident=incident))
    return int(set(sent) != issues)


def report(now):
    """Read-only summary for the independent daily check. Emit allowlisted text only."""
    try:
        state = json.loads((BASE / "alerts.json").read_bytes())
        if age(now, state["checked"]) > timedelta(minutes=75):
            return "Mac monitor stale. Check local.quantlab.alerts and Mac wake time."
        issues = state["issues"]
        if not isinstance(issues, list) or not isinstance(state["sent"], dict):
            raise ValueError
        lines = [MESSAGES[key] for key in issues if key != "review" or key not in state["sent"]]
        if set(state["sent"]) != set(issues):
            lines.append("Mac notification submission failed. Check Script Editor notifications.")
        return " ".join(lines) or "OK"
    except (OSError, KeyError, TypeError, ValueError):
        return "Mac monitor status unavailable. Check local.quantlab.alerts."


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--report", action="store_true")
    mode.add_argument("--test", action="store_true")
    args = parser.parse_args()
    now = datetime.now(UTC)
    if args.report:
        summary = report(now)
        print(summary)
        return int(summary != "OK")
    elif args.test:
        notify("Test only", "This is a test of collection and backup notifications.")
    else:
        return check(now, retry=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
