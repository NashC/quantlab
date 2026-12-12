"""Offline replay of immutable EODHD daily observations and their revision history."""
import json
import stat
from bisect import bisect_left, bisect_right
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import collect as c
import revisions
import universe


def window(today):
    """Leave a margin before the next UTC budget, even on winter Fridays."""
    return (datetime.combine(today, time(18, 15), c.NY).astimezone(UTC),
            datetime.combine(today, time(23, 50), UTC))


def trading_dates(today):
    dates = c.sessions(today, today + c.DAY)
    return dates if dates[-1] == str(today) else None


def fingerprints():
    return {name: c.sha(Path(__file__).with_name(name).read_bytes())
            for name in ("collect.py", "daily.py", "daily_audit.py", "universe.py", "revisions.py")}


def _file(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise c.Reject("Invalid daily file")
    return path.read_bytes()


def _values(folder, name, kind, meta):
    raw = _file(folder / name)
    if c.sha(raw) != meta["files"][name]["sha256"]:
        raise c.Reject("Daily archive checksum mismatch")
    return c.normalize(raw, kind, meta["sessions"], meta["today"])


def revision(previous, name, kind, data, sessions):
    old = old_sessions = None
    if previous is not None:
        meta = json.loads(_file(previous / "receipt.json"))
        old_sessions = meta["sessions"]
        old = _values(previous, name, kind, meta)
    return revisions.compare(kind, old, data, old_sessions, sessions)


def _timestamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0):
        raise c.Reject("Expected UTC daily timestamp")
    return stamp


def _verify(folder, previous, quota):
    today = date.fromisoformat(folder.name)
    start, cutoff = window(today)
    dates = trading_dates(today)
    marker = json.loads(_file(folder / "started.json"))
    receipt = json.loads(_file(folder / "receipt.json"))
    began = _timestamp(marker["started"])
    completed = _timestamp(receipt["completed"])
    if (not dates or _timestamp(marker["deadline"]) != cutoff
            or not start <= began <= completed < cutoff or completed > c.now()):
        raise c.Reject("Invalid daily collection window")
    if (receipt["today"] != folder.name or receipt["calendar"] != c.CALENDAR_SHA256
            or receipt["sessions"] != dates or receipt["source"] != "EODHD"
            or receipt["purpose"] != "secondary_review"
            or receipt["previous"] != (previous.name if previous else None)):
        raise c.Reject("Daily receipt metadata mismatch")
    code = receipt["code"]
    if (code.keys() != fingerprints().keys()
            or any(bytes.fromhex(h).hex() != h or len(h) != 64 for h in code.values())):
        raise c.Reject("Invalid daily fingerprints")
    names = {f"{symbol}-{kind}.json" for symbol, kind in universe.PLAN}
    if (receipt["files"].keys() != names
            or {p.name for p in folder.iterdir()} != names | {"started.json", "receipt.json"}):
        raise c.Reject("Unexpected or incomplete daily files")
    flags = []
    last_received = began
    cursor = bisect_left(quota.times, began)
    for symbol, kind in universe.PLAN:
        name = f"{symbol}-{kind}.json"
        item = receipt["files"][name]
        received = _timestamp(item["received"])
        end = bisect_right(quota.times, received)
        if not last_received <= received <= completed or end <= cursor:
            raise c.Reject("Invalid daily retrieval time or missing quota reservation")
        cursor = end
        last_received = received
        data = _values(folder, name, kind, receipt)
        if (item["first"] != dates[0] or item["through"] != dates[-1]
                or item["rows"] != len(data)):
            raise c.Reject("Daily request metadata mismatch")
        report = revision(previous, name, kind, data, dates)
        if report != item["revision"]:
            raise c.Reject("Daily revision mismatch")
        if report["review"]:
            flags.append(name)
    if receipt["flags"] != flags or receipt["status"] != ("review" if flags else "collected"):
        raise c.Reject("Daily review mismatch")
    return flags


def _history(root, today):
    days = root / "days"
    if days.is_symlink():
        raise c.Reject("Invalid daily archive")
    completed, failed, incomplete = [], [], []
    calendar = c.CALENDAR.read_bytes()
    if c.sha(calendar) != c.CALENDAR_SHA256:
        raise c.Reject("Pinned calendar checksum mismatch")
    sessions = calendar.decode("ascii").splitlines()
    folders = sorted(days.iterdir()) if days.exists() else []
    for folder in folders:
        day = date.fromisoformat(folder.name)
        if (day > today or str(day) != folder.name or folder.name not in sessions
                or folder.is_symlink() or not folder.is_dir()):
            raise c.Reject("Invalid daily directory")
        receipt = folder / "receipt.json"
        if receipt.is_symlink():
            raise c.Reject("Invalid daily receipt")
        if receipt.exists():
            completed.append(folder)
        elif (folder / "failure.json").exists():
            failed.append(folder.name)
        else:
            incomplete.append(folder.name)
    return completed, failed, incomplete, folders, sessions


def latest(root, today, quota):
    """Validate the baseline before spending. Full replay is a separate offline operation."""
    completed, _, _, _, _ = _history(root, today)
    if not completed:
        return None
    _verify(completed[-1], completed[-2] if len(completed) > 1 else None, quota)
    return completed[-1]


def verify(root):
    """Replay without credentials, network access or state writes, including on a restore."""
    quota = c.Quota(root, None)
    clock = c.now()
    today = clock.astimezone(c.NY).date()
    completed, failed, incomplete, folders, sessions = _history(root, today)
    if not completed:
        raise c.Reject("No completed daily observations")
    previous = None
    reviews = {}
    for folder in completed:
        flags = _verify(folder, previous, quota)
        if flags:
            reviews[folder.name] = flags
        previous = folder
    present = {p.name for p in folders}
    missed = [s for s in sessions if folders[0].name <= s <= str(today)
              and s not in present and clock >= window(date.fromisoformat(s))[1]]
    return dict(verified=len(completed), latest=previous.name, review=reviews,
                failed=failed, incomplete=incomplete, missed=missed)
