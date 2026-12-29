"""Offline replay of immutable EODHD daily observations and their revision history."""
import json
import stat
from bisect import bisect_left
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


def _evidence(folder):
    return {name: c.sha(_file(folder / name)) for name in ("started.json", "receipt.json")}


def publish(folder, receipt):
    """Seal completed observations separately so a vanished day cannot reset the baseline."""
    index = folder.parent.parent / "daily-index"
    c.ensure_directory(index)
    c.write(folder / "receipt.json", receipt)
    c.write(index / f"{folder.name}.json", _evidence(folder))


def _check_index(root, completed):
    index = root / "daily-index"
    if index.is_symlink() or (index.exists() and not index.is_dir()):
        raise c.Reject("Invalid daily index")
    entries = {p.name for p in index.iterdir()} if index.exists() else set()
    if entries != {f"{folder.name}.json" for folder in completed}:
        raise c.Reject("Missing daily receipt or index entry")
    for folder in completed:
        try:
            entry = json.loads(_file(index / f"{folder.name}.json"))
            if entry != _evidence(folder):
                raise c.Reject("Daily receipt or start marker changed")
        except (OSError, ValueError):
            raise c.Reject("Unreadable daily receipt index") from None


def _values(folder, name, kind, meta):
    raw = _file(folder / name)
    if c.sha(raw) != meta["files"][name]["sha256"]:
        raise c.Reject("Daily archive checksum mismatch")
    return c.normalize(raw, kind, meta["sessions"], meta["today"], include_dates=True)


def revision(previous, name, kind, data, sessions, *, current=None, legacy=False):
    old = old_sessions = None
    if previous is not None:
        meta = json.loads(_file(previous / "receipt.json"))
        old_sessions = meta["sessions"]
        old = _values(previous, name, kind, meta)
    schedules = {}
    if previous is not None and kind == "eod" and current and not legacy:
        split = name.removesuffix("-eod.json") + "-splits.json"
        folder, receipt = current
        if split in receipt["files"] and split in meta["files"]:
            schedules = dict(old_splits=_values(previous, split, "splits", meta),
                             new_splits=_values(folder, split, "splits", receipt))
    return revisions.compare(kind, old, data, old_sessions, sessions, legacy=legacy, **schedules)


def _timestamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0):
        raise c.Reject("Expected UTC daily timestamp")
    return stamp


def _verify(folder, previous, quota, *, versions=None):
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
    current = fingerprints()
    if code.keys() != current.keys():
        raise c.Reject("Invalid daily fingerprints")
    for module, digest in code.items():
        if digest == current[module]:
            continue
        # Historical sources are evidence only. Never execute code from an archive.
        if len(digest) != 64 or bytes.fromhex(digest).hex() != digest:
            raise c.Reject("Invalid daily fingerprint")
        if versions is None:
            versions = folder.parent.parent / "versions"
            if not versions.exists():
                versions = Path(__file__).with_name("versions")
        archived = versions / f"{digest}.py"
        if not archived.is_file() or c.sha(_file(archived)) != digest:
            raise c.Reject("Missing or changed daily code version")
    names = {f"{symbol}-{kind}.json" for symbol, kind in universe.PLAN}
    if (receipt["files"].keys() != names
            or {p.name for p in folder.iterdir()} != names | {"started.json", "receipt.json"}):
        raise c.Reject("Unexpected or incomplete daily files")
    flags = []
    seen = {}
    last_received = began
    cursor = bisect_left(quota.times, began)
    for symbol, kind in universe.PLAN:
        name = f"{symbol}-{kind}.json"
        item = receipt["files"][name]
        received = _timestamp(item["received"])
        attempts = [_timestamp(stamp) for stamp in item["attempts"]]
        # The account lock excludes other jobs through all attempts and retries.
        if (not 1 <= len(attempts) <= 3
                or quota.times[cursor:cursor + len(attempts)] != attempts
                or not last_received <= attempts[0] <= attempts[-1] <= received <= completed):
            raise c.Reject("Invalid daily retrieval time or missing quota reservation")
        cursor += len(attempts)
        last_received = received
        data = _values(folder, name, kind, receipt)
        if kind == "eod":
            universe.check_distinct(seen, symbol, data)
        if (item["first"] != dates[0] or item["through"] != dates[-1]
                or item["rows"] != len(data)):
            raise c.Reject("Daily request metadata mismatch")
        legacy = code["revisions.py"] in {
            "fa347368e1ee28ec10c115b192216c995eadf31a9479c97bf0a3555aa4a9cc22",
            "d7950fa7bb85375fb966fad8bcf472db05564363a417aa27136e155219bdec3c",
        }
        report = revision(previous, name, kind, data, dates, current=(folder, receipt), legacy=legacy)
        if report != item["revision"]:
            raise c.Reject("Daily revision mismatch")
        if report["review"]:
            flags.append(name)
    if cursor < len(quota.times) and quota.times[cursor] < completed:
        raise c.Reject("Unaccounted daily quota reservation")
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
    _check_index(root, completed)
    return completed, failed, incomplete, folders, sessions


def latest(root, today, quota):
    """Validate the baseline before spending. Full replay is a separate offline operation."""
    completed, _, _, _, _ = _history(root, today)
    if not completed:
        return None
    _verify(completed[-1], completed[-2] if len(completed) > 1 else None, quota)
    return completed[-1]


def verify(root, *, versions=None):
    """Replay without credentials, network access or state writes, including on a restore."""
    quota = c.Quota(root, None)
    clock = c.now()
    today = clock.astimezone(c.NY).date()
    completed, failed, incomplete, folders, sessions = _history(root, today)
    marker = root / "daily-start.txt"
    if marker.exists() or marker.is_symlink():
        # A newly deployed feed can have no observations, including after
        # an interrupted first attempt. Account for gaps from activation.
        raw = _file(marker).decode("ascii")
        start = date.fromisoformat(raw.rstrip("\n")).isoformat()
        if (raw != start + "\n" or not "2026-01-01" <= start <= "2028-12-31"
                or start > str(today) or (folders and folders[0].name < start)):
            raise c.Reject("Invalid daily activation date")
    elif not completed:
        raise c.Reject("No completed daily observations")
    else:
        start = folders[0].name
    previous = None
    reviews = {}
    for folder in completed:
        flags = _verify(folder, previous, quota, versions=versions)
        if flags:
            reviews[folder.name] = flags
        previous = folder
    present = {p.name for p in folders}
    missed = [s for s in sessions if start <= s <= str(today)
              and s not in present and clock >= window(date.fromisoformat(s))[1]]
    return dict(verified=len(completed), latest=previous.name if previous else None, review=reviews,
                failed=failed, incomplete=incomplete, missed=missed)
