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
    "pi_clock": "Pi clock is unsynchronized or differs from the Mac by over a minute. Check time sync.",
    "pi_space": "Pi storage below 5 GiB. Check space for collection and research backups.",
    "deployment": "Pi deployment differs from the Mac release. Check collector files and systemd units.",
    "export": "Pi backup export socket disabled or unhealthy.",
    "actions_review": "Rotating ETF dividends or splits need review. See actions in status.json.",
    "actions_gap": "Rotating action batch missing or interrupted. Check actions in status.json and the Pi journal.",
    "actions_timer": "Pi rotating action timer disabled or unhealthy.",
    "actions_service": "Pi rotating action service failed.",
    "daily_quality": "Daily check unavailable. Inspect status.json and the pinned calendar.",
    "daily_timer": "Pi daily timer disabled or unhealthy. Check quantlab-eodhd-daily.timer.",
    "daily_service": "Pi daily service failed. Check the quantlab-eodhd-daily journal.",
    "daily_failed": "Daily collection failed. Check the Pi failure receipt.",
    "daily_incomplete": "Daily collection interrupted. Inspect the Pi daily archive.",
    "daily_missed": "Daily collection unconfirmed. Check the timer and daily receipts.",
    "daily_review": "Daily ETF revisions or action flags. Review status.json and daily receipts.",
    "daily_gap": "Past daily collection gaps detected. See status.json for dates.",
    "quality": "Data quality check unavailable. Check the primary reference and quality.json.",
    "investigate": "Price, action, coverage or decision discrepancy. Inspect quality.json.",
    "review": "Data revisions, volume, payouts or reference coverage need review. See quality.json.",
    "timer": "Pi collection timer disabled or unhealthy.",
    "service": "Pi collection service failed. Check its journal.",
    "pi": "Cannot check the Pi. Check network and SSH.",
    "week": "Weekly collection unconfirmed. Inspect Pi receipts.",
    "market": "Local market refresh failed, unloaded or stale. Check local.quantlab.market and the dashboard timestamps.",
    "agent": "Mac backup job unavailable. Check LaunchAgents.",
    "status": "Backup status missing or invalid.",
    "collector": "Pi archive backup failed. Check status.json.",
    "research": "Research backup failed. Check status.json.",
    "references": "Reference collection, freshness or restored replay needs attention. Check Data health.",
    "reference_review": "Reference dates, revisions or withheld intervals need review. Check Data health.",
    "collector_late": "Pi archive backup stalled or stale.",
    "research_late": "Research backup stalled or stale.",
}
ROUTINE = {"actions_review", "review", "daily_review", "daily_gap", "reference_review"}
DAILY_FAILURES = {"FAILED": "daily_failed", "INCOMPLETE": "daily_incomplete",
                  "MISSED": "daily_missed"}
PROBE = ("/usr/bin/systemctl show --no-pager "
         "--all --property=Id,LoadState,ActiveState,UnitFileState,Result,NeedDaemonReload,DropInPaths,"
         "SubState,NextElapseUSecRealtime,FragmentPath "
         "quantlab-eodhd.timer quantlab-eodhd.service")
SCRIPT = b'''on run argv
    display notification (item 1 of argv) with title "QuantLab" subtitle (item 2 of argv)
end run
'''


SEPARATOR = "\n--quantlab-release--\n"

# Query a representative instance without starting it. systemctl show cannot
# resolve a bare template, and the socket has its own separate unit settings.
EXPORT_INSTANCE = "quantlab-export@quantlab-check.service"
RESOURCES = "\n--quantlab-resources--\n"


def resource_issues(output, start, end):
    epoch, sync, state, vault = output.splitlines()
    issues = set()
    if sync != "yes" or not start - 60 <= int(epoch) <= end + 60:
        issues.add("pi_clock")
    for entry in (state, vault):
        available, block_size = map(int, entry.split())
        if available * block_size < 5 * backup.GIB:
            issues.add("pi_space")
    return issues


def timer_armed(timer):
    # systemd temporarily reports running while the triggered service is active.
    return timer.get("SubState") == "running" or (
        timer.get("SubState") == "waiting" and
        timer.get("NextElapseUSecRealtime") not in (None, "", "n/a", "infinity", "0"))


def release_hashes(actions=False):
    # Only fixed non-secret filenames are compared. The Mac's installed release
    # supplies the expected bytes, independently of the Pi's exported versions.
    here = Path(__file__).resolve().parent
    app = here if (here / "collect.py").is_file() else here.parent
    scripts = (*backup.DAILY_MODULES, "xnys.txt")
    units = ("quantlab-eodhd.timer", "quantlab-eodhd.service",
             "quantlab-eodhd-daily.timer", "quantlab-eodhd-daily.service")
    if actions:
        scripts += ("actions.py",)
        units += ("quantlab-eodhd-actions.timer", "quantlab-eodhd-actions.service")
    files = {"/opt/quantlab-collector/" + f: app / f for f in scripts}
    files.update({"/etc/systemd/system/" + f: app / f for f in units})
    files.update({"/etc/systemd/system/" + f: here / f
                  for f in ("quantlab-export.socket", "quantlab-export@.service")})
    return {f: backup.sha(p.read_bytes()) for f, p in files.items()}


def pi_issues(daily=False, actions=False):
    try:
        probe = PROBE
        if daily:
            expected = release_hashes(actions)
            if actions:
                probe += " quantlab-eodhd-actions.timer quantlab-eodhd-actions.service"
            probe += " quantlab-eodhd-daily.timer quantlab-eodhd-daily.service quantlab-export.socket"
            probe += " " + EXPORT_INSTANCE
            probe += " && printf '\\n--quantlab-release--\\n' && /usr/bin/sha256sum " + " ".join(expected)
            probe += (" && printf '\\n--quantlab-resources--\\n' && /usr/bin/date +%s"
                      " && /usr/bin/timedatectl show --property=NTPSynchronized --value"
                      " && /usr/bin/stat -f -c '%a %S' /var/lib /home/nash/.quantlab-vault")
        start = time.time()
        output = backup.run([*backup.SSH, backup.HOST, probe], timeout=25).decode()
        output, _, resources = output.partition(RESOURCES)
        output, _, hashes = output.partition(SEPARATOR)
        units = {}
        for block in output.strip().split("\n\n"):
            unit = dict(line.split("=", 1) for line in block.splitlines())
            units[unit["Id"]] = unit
        issues = set()
        services = [("quantlab-eodhd", "")]
        if daily:
            if resources:
                issues.update(resource_issues(resources, start, time.time()))
            else:
                issues.add("deployment")
            services.append(("quantlab-eodhd-daily", "daily_"))
            if actions:
                services.append(("quantlab-eodhd-actions", "actions_"))
            socket = units.get("quantlab-export.socket", {})
            if (socket.get("LoadState") != "loaded" or socket.get("ActiveState") != "active"
                    or socket.get("UnitFileState") != "enabled" or socket.get("Result") != "success"):
                issues.add("export")
            if (units.get(EXPORT_INSTANCE, {}).get("LoadState") != "loaded"
                    or any(unit.get("FragmentPath") != "/etc/systemd/system/" +
                           ("quantlab-export@.service" if key == EXPORT_INSTANCE else key)
                           for key, unit in units.items())
                    or hashes.splitlines() != [f"{digest}  {name}" for name, digest in expected.items()]
                    or any(unit.get("NeedDaemonReload") != "no" or unit.get("DropInPaths") != ""
                           for unit in units.values())):
                issues.add("deployment")
        for name, prefix in services:
            timer = units.get(name + ".timer", {})
            service = units.get(name + ".service", {})
            if (timer.get("LoadState") != "loaded" or timer.get("ActiveState") != "active"
                    or timer.get("UnitFileState") != "enabled" or timer.get("Result") != "success"
                    or (daily and not timer_armed(timer))):
                issues.add(prefix + "timer")
            # A successful oneshot normally sits inactive between runs.
            if (service.get("LoadState") != "loaded" or service.get("ActiveState") == "failed"
                    or service.get("Result") != "success"):
                issues.add(prefix + "service")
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


def daily_issues(daily, metadata):
    """Surface current failures and batch any previously unseen historical findings."""
    try:
        state = daily["status"]
        if daily["ok"] is not True or state not in {*DAILY_FAILURES, "CLEAR", "WAITING", "REVIEW"}:
            return {"daily_quality"}
        issues = set()
        if not isinstance(daily["review"], dict):
            return {"daily_quality"}
        reviews = daily["review"].copy()
        if "actions" in daily:
            metadata["actions_active"] = True
            extra = daily["actions"]
            if extra["review"]:
                metadata["actions_review"] = date.fromisoformat(max(extra["review"])).isoformat()
                issues.add("actions_review")
            if extra["failed"] or extra["missed"]:
                metadata["actions_gap"] = date.fromisoformat(max(extra["failed"] + extra["missed"])).isoformat()
                issues.add("actions_gap")
        gaps = daily["missed"] + daily["failed"] + daily["incomplete"]
        if not isinstance(reviews, dict) or not isinstance(gaps, list):
            return {"daily_quality"}
        if reviews:
            metadata["daily_review"] = date.fromisoformat(max(reviews)).isoformat()
            issues.add("daily_review")
        if gaps:
            metadata["daily_gap"] = date.fromisoformat(max(gaps)).isoformat()
            issues.add(DAILY_FAILURES.get(state, "daily_gap"))
        if (state == "REVIEW" and daily["latest"] not in reviews) or (state in DAILY_FAILURES and not gaps):
            return {"daily_quality"}
        return issues
    except (KeyError, TypeError, ValueError):
        return {"daily_quality"}


def verified_daily_issues(job, metadata):
    # Recompute at export time. A restore finishing after 18:35 cannot turn
    # a pre-deadline export into a miss.
    try:
        point = json.loads((BASE / "collector.json").read_bytes())
        exported = datetime.fromisoformat(job.get("export_at", job["checked"]))
        checked = datetime.fromisoformat(job["checked"])
        if (exported > checked or point["snapshot"] != job["snapshot"]
                or point["replay_checksum"] != backup.replay_checksum(point)
                or backup.daily_status(point, exported) != job["daily"]):
            return {"daily_quality"}
        return daily_issues(job["daily"], metadata)
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        return {"daily_quality"}


def reference_level(job, now):
    """Check retained restore evidence and timing independently of the collection process."""
    try:
        ref = job["references"]
        checked = datetime.fromisoformat(job["checked"])
        due = datetime.fromisoformat(ref["due"])
        if (job["ok"] is not True or ref["ok"] is not True or
                ref["snapshot"] != job["snapshot"] or age(now, job["checked"]) > timedelta(minutes=100)
                or due != backup.reference_due(due) or due > backup.reference_due(checked)
                or due < backup.reference_due(now - timedelta(minutes=35))):
            return "Attention"
        rows = ref["series"]
        if not {"curve", "bills"} <= rows.keys() or ref["captures"] < len(rows):
            return "Attention"
        review = False
        for key, row in rows.items():
            if (row["state"] not in ("Verified", "Review") or row["series"] != key
                    or len(row["receipt"]) != 64 or row["rows"] < 1):
                return "Attention"
            observed = datetime.fromisoformat(row["observed"])
            if observed.tzinfo is None or observed > checked + timedelta(seconds=1):
                return "Attention"
            if key in ("curve", "bills"):
                lag = (due.date() - date.fromisoformat(row["last"])).days
                if observed < due or lag > 4 or (lag > 0 and row["state"] == "Verified"):
                    return "Attention"
            review |= bool(row["flags"]) or row["state"] == "Review"
        return "Review" if review else "Clear"
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return "Attention"


def reference_matches(job):
    """Use the same restore evidence for alert delivery and both dashboard pages."""
    try:
        point = json.loads((backup.BASE / "research.json").read_bytes())
        report = job["references"]
        due = datetime.fromisoformat(report["due"])
        failed = [k for k, row in report["series"].items() if row["state"] == "Failed"]
        return (due == backup.reference_due(due)
                and point["research_checksum"] == backup.research_checksum(point)
                and point["reference_release"] == backup.reference_release()
                and point["snapshot"] == job["snapshot"] and point["restored"] == job["restored"]
                and backup.reference_inventory_matches(point["reference_audit"], point["authority"])
                and backup.reference_status(point, {"failed": failed}, due) == report)
    except (KeyError, OSError, ValueError, TypeError, AttributeError, OverflowError):
        return False


def reference_issues(job, now):
    if "references" not in job and backup.reference_release() is None:
        return set()
    level = reference_level(job, now)
    if level == "Attention" or not reference_matches(job):
        return {"references"}
    return {"reference_review"} if level == "Review" else set()


def market_issues(now):
    # This job is optional and has its own schedule. The collector can advance
    # before the next market refresh, so snapshot equality is not required here.
    app = BASE.parent / "MarketTools"
    plist = "local.quantlab.market.plist"
    paused = (app / plist).exists() and not (backup.HOME / "Library/LaunchAgents" / plist).exists()
    if not (app / "market/refresh.py").is_file() or paused:
        return set()
    try:
        raw = backup.run(["/bin/launchctl", "print", f"gui/{os.getuid()}/local.quantlab.market"],
                         timeout=10)
        lines = {line.strip() for line in raw.splitlines()}
        if b"state = running" not in lines and b"last exit code = 0" not in lines:
            return {"market"}
        root = BASE.parent / "Market"
        pages = [root / "health.html"]
        if (root / "DEVELOPMENT").exists():
            pages.append(root / "dashboard.html")
        for page in pages:
            info = page.stat()
            stamp = datetime.fromtimestamp(info.st_mtime, UTC)
            if (page.is_symlink() or not page.is_file() or not info.st_size
                    or not -timedelta(minutes=5) <= now - stamp <= timedelta(minutes=100)):
                return {"market"}
        return set()
    except (backup.Failure, subprocess.TimeoutExpired, OSError, ValueError, OverflowError):
        return {"market"}


def backup_issues(now, metadata=None):
    if metadata is None:
        metadata = {}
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
                metadata.setdefault("pending", set()).add(name)
                if now - modified > timedelta(minutes=45) or modified > now + timedelta(minutes=5):
                    issues.add(name + "_late")
                continue
            if age(now, job["checked"]) > timedelta(minutes=100):
                issues.add(name + "_late")
            if job["ok"] is False:
                issues.add(name)
            elif job["ok"] is not True:
                issues.add("status")
            elif name == "research":
                issues.update(reference_issues(job, now))
                if "reference_review" in issues:
                    metadata["ref_incident"] = backup.fingerprint({
                        k: r["receipt"] for k, r in job["references"]["series"].items() if r["flags"]
                    })
            elif name == "collector":
                if "daily" in job:
                    metadata["daily_active"] = True
                    issues.update(verified_daily_issues(job, metadata))
                elif metadata.get("daily_active"):
                    issues.add("daily_quality")
                through = date.fromisoformat(job["through"])
                if job.get("overdue") or through < expected_week(datetime.fromisoformat(job["checked"])):
                    issues.add("week")
                if issue := quality_issue(job):
                    issues.add(issue)
                    if issue in {"review", "investigate"}:
                        metadata["incident"] = job["quality"]["incident"]
        except (KeyError, ValueError, TypeError, AttributeError):
            issues.add("status")
    return issues


def notify(subtitle, message):
    # Pass fixed labels as arguments. Never interpolate logs into AppleScript.
    backup.run(["/usr/bin/osascript", "-", message, subtitle], data=SCRIPT, timeout=15)


def observe(now, daily_active, actions_active=False):
    metadata = {"daily_active": daily_active, "actions_active": actions_active}
    issues = backup_issues(now, metadata) | market_issues(now)
    return issues | pi_issues(metadata["daily_active"], metadata.get("actions_active", False)), metadata


def check(now, *, retry=False):
    path = BASE / "alerts.json"
    try:
        previous = json.loads(path.read_bytes())
        if not isinstance(previous, dict):
            previous = {}
    except (OSError, ValueError):
        previous = {}
    # A missing notification cache during a backup outage must not disable
    # deployment checks for an already activated daily archive.
    daily_active = previous.get("daily_active") is True
    actions_active = previous.get("actions_active") is True
    if not daily_active or not actions_active:
        try:
            point = json.loads((BASE / "collector.json").read_bytes())
            daily_active |= "daily" in point or "daily-start.txt" in point.get("history", {})
            actions_active |= "actions/start.txt" in point.get("history", {})
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    issues, metadata = observe(now, daily_active, actions_active)
    # At login or wake, launchd can start both jobs before Wi-Fi is up.
    if retry and issues.intersection({"pi", "pi_clock", "agent", "market", "status", "collector_late", "research_late"}):
        time.sleep(30)
        now = datetime.now(UTC)
        issues, metadata = observe(now, metadata["daily_active"], metadata.get("actions_active", False))
    # A job in progress has no new outcome. Preserve outstanding failures and
    # their reminder timestamps until we have an actual result.
    pending = metadata.get("pending", set())
    prior_issues = previous.get("issues")
    unknown = "collector" in pending or bool(issues & {"collector", "status"})
    if isinstance(prior_issues, list):
        if unknown:
            issues.update(key for key in ("collector", "week", "quality", "daily_quality")
                          if key in prior_issues)
        if unknown or "quality" in issues:
            issues.update(key for key in ("review", "investigate") if key in prior_issues)
            metadata["incident"] = previous.get("incident")
        if unknown or "daily_quality" in issues:
            issues.update(key for key in DAILY_FAILURES.values() if key in prior_issues)
        if "research" in pending:
            issues.update({"research", "references", "reference_review"}.intersection(prior_issues))
            metadata["ref_incident"] = previous.get("ref_incident")
    # A new quality incident can arrive before the previous reminder expires.
    incident = metadata.get("incident")
    # Retain successful submissions across transient backup failures and pending jobs.
    # After recovery notify once about gaps first seen while the Mac was asleep.
    seen = previous.get("daily_seen", {})
    if not isinstance(seen, dict):
        seen = {}
    if (unknown or "daily_quality" in issues) and "daily_gap" in seen:
        metadata["daily_gap"] = seen["daily_gap"]
    dated = {"daily_review", "daily_gap", "actions_gap", "actions_review"}
    for key in dated:
        # A late same-day receipt can leave an older gap as the last recorded one.
        if key in issues and isinstance(seen.get(key), str) and metadata[key] <= seen[key]:
            issues.discard(key)
    sent = {}
    # Previously seen routine daily findings were removed above.
    for key in issues - dated:
        try:
            stamp = previous["sent"][key]
            if age(now, stamp) < timedelta(days=1) or key in {"review", "reference_review"}:
                sent[key] = stamp
        except (KeyError, ValueError, TypeError):
            continue
    if incident and previous.get("incident") != incident:
        sent.pop("review", None)
        sent.pop("investigate", None)
    # A new failed session warrants a notice even inside the reminder interval.
    if metadata.get("daily_gap") != seen.get("daily_gap"):
        for key in DAILY_FAILURES.values():
            sent.pop(key, None)
    if metadata.get("ref_incident") != previous.get("ref_incident"):
        sent.pop("reference_review", None)
    due = sorted(issues - sent.keys())
    stamp = now.isoformat(timespec="seconds")
    if due:
        try:
            title = "Data review" if set(due) <= ROUTINE else "Action needed"
            notify(title, " ".join(MESSAGES[key] for key in due))
        except (OSError, subprocess.TimeoutExpired, backup.Failure):
            pass  # The next run retries. The independent check can see unsent issues.
        else:
            sent.update(dict.fromkeys(due, stamp))
    for key in dated & sent.keys():
        seen[key] = metadata[key]
    if "daily_gap" in metadata and set(sent).intersection(DAILY_FAILURES.values()):
        seen["daily_gap"] = metadata["daily_gap"]
    backup.save(path, dict(checked=stamp, issues=sorted(issues), sent=sent, incident=incident,
                           ref_incident=metadata.get("ref_incident"),
                           daily_seen=seen, daily_active=metadata["daily_active"],
                           actions_active=metadata.get("actions_active", False)))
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
        lines = [MESSAGES[key] for key in issues if key not in ROUTINE or key not in state["sent"]]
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
