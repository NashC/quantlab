"""Private weekly EODHD snapshots for feed qualification. Python 3.13, no dependencies."""
import argparse
import fcntl
import hashlib
import http.client
import json
import os
import shutil
import stat
import sys
import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
CALENDAR = Path(__file__).with_name("xnys.txt")
SYMBOLS = ("SPY", "BIL")
ENDPOINTS = ("eod", "div", "splits")
LIMIT = 2_000_000
DAY = timedelta(days=1)
CALENDAR_SHA256 = "2a3ff34a92159bedf3a3d6bad18be024017866f83c48f21981a86b55aab75300"


class Reject(Exception):
    """Only fixed messages and non-sensitive metadata may be logged."""


def now():
    return datetime.now(UTC)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sync_directory(path):
    fd = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def ensure_directory(path):
    if not path.is_dir():
        path.mkdir(mode=0o700)
        sync_directory(path.parent)


def write(path, data):
    """Publish a complete file once, even if another writer wins or the disk fills."""
    if not isinstance(data, bytes):
        data = json.dumps(data, sort_keys=True, indent=2, default=str).encode()
    with NamedTemporaryFile(dir=path.parent, prefix=".pending-") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
        os.link(file.name, path)
    sync_directory(path.parent)


def read(path):
    return json.loads(path.read_bytes())


def private_credential(meta):
    # systemd can grant the dynamic user access via an ACL mask on root:root files.
    if not stat.S_ISREG(meta.st_mode) or meta.st_uid not in (0, os.geteuid()):
        return False
    mode = stat.S_IMODE(meta.st_mode)
    return mode == 0o400 or (mode == 0o440 and meta.st_uid == meta.st_gid == 0)


def token():
    source = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "eodhd_token"
    if not private_credential(source.lstat()):
        raise Reject("Credential permissions")
    key = source.read_bytes().rstrip(b"\r\n")
    if not 8 <= len(key) <= 1024 or any(c < 33 or c > 126 or c in b"/?=&" for c in key):
        raise Reject("Invalid credential")
    return key


def window(clock):
    local = clock.astimezone(NY)
    saturday = local.date() - timedelta(days=(local.weekday() - 5) % 7)
    start = datetime.combine(saturday, datetime.min.time(), NY).replace(hour=8)
    return start, start + timedelta(days=1, hours=10)


def sessions(today, saturday):
    if not date(2026, 1, 1) <= today <= date(2028, 12, 31):
        raise Reject("Refresh pinned XNYS calendar")
    first = today - timedelta(days=364)
    calendar = CALENDAR.read_bytes()
    if sha(calendar) != CALENDAR_SHA256:
        raise Reject("Pinned calendar checksum mismatch")
    expected = [d for d in calendar.decode("ascii").splitlines()
                if first.isoformat() <= d < saturday.isoformat()]
    if len(expected) < 220 or saturday - date.fromisoformat(expected[-1]) > 4 * DAY:
        raise Reject("Invalid XNYS window")
    return expected


def reserve(root):
    # Reservations survive interruptions. Space all sends, including retries, across runs.
    calls = root / "calls"
    ensure_directory(calls)
    previous = max((p.stat().st_mtime for p in calls.iterdir()), default=0)
    wait = previous + 6.1 - time.time()
    if wait > 30:
        raise Reject("Clock moved backwards")
    if wait > 0:
        time.sleep(wait)
    today = now().date()
    used = len(list(calls.glob(f"{today}-*")))
    # Six calls from the Mac qualification share the initial UTC day's allowance.
    allowance = 12 if today == date(2026, 12, 12) else 18
    if used >= allowance:
        raise Reject("Local daily quota exhausted")
    write(calls / f"{today}-{used:02}", {"reserved": now()})


def request(symbol, endpoint, first, last, key):
    query = urlencode({"from": first, "to": last, "fmt": "json", "api_token": key})
    conn = http.client.HTTPSConnection("eodhd.com", timeout=25)
    try:
        conn.request("GET", f"/api/{endpoint}/{symbol}.US?{query}",
                     headers={"Accept": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return response.status, response.getheader("Retry-After"), b""
        data = response.read(LIMIT + 1)
        if len(data) > LIMIT or key in data:
            raise Reject("Unsafe or oversized response")
        return 200, None, data
    finally:
        conn.close()


def backoff(header, attempt):
    delay = 10 * 2**attempt
    if header:
        if header.isdecimal():
            delay = max(delay, int(header))
        else:
            delay = max(delay, (parsedate_to_datetime(header) - now()).total_seconds())
    if delay > 180:
        raise Reject("Retry-After exceeds run budget")
    return delay


def fetch(root, symbol, endpoint, first, last, key, cutoff):
    for attempt in range(3):
        reserve(root)
        if now() >= cutoff:
            raise Reject("Weekend deadline elapsed")
        try:
            status, retry, data = request(symbol, endpoint, first, last, key)
        except (TimeoutError, ConnectionResetError, http.client.IncompleteRead):
            status, retry = 504, None
        if status == 200:
            return data
        if attempt == 2 or not (status == 429 or 500 <= status < 600):
            raise Reject(f"{symbol} {endpoint} HTTP {status}")
        time.sleep(backoff(retry, attempt))


def positive(value):
    x = Decimal(str(value))
    if not x.is_finite() or x <= 0 or abs(x.adjusted()) > 30:
        raise Reject("Invalid numeric field")
    return x


def normalize(raw, kind, expected, today):
    rows = json.loads(raw, parse_float=Decimal)
    if not isinstance(rows, list):
        raise Reject("Expected JSON array")
    values = {}
    for row in rows:
        day = row["date"]
        if day in values or day != date.fromisoformat(day).isoformat():
            raise Reject("Duplicate or invalid date")
        if day not in expected and not (kind == "splits" and expected[-1] < day <= today):
            raise Reject("Unexpected session")
        if kind == "eod":
            fields = ("open", "high", "low", "close", "volume", "adjusted_close")
            bar = tuple(positive(row[k]) for k in fields)
            opening, high, low, close, volume, _ = bar
            if not low <= min(opening, close) <= max(opening, close) <= high:
                raise Reject("Inconsistent bar")
            if volume != volume.to_integral_value():
                raise Reject("Fractional volume")
            values[day] = bar
        elif kind == "div":
            if row["currency"] != "USD":
                raise Reject("Unexpected distribution currency")
            values[day] = positive(row["unadjustedValue"])
        else:
            numerator, denominator = row["split"].split("/")
            values[day] = positive(numerator) / positive(denominator)
    if kind == "eod" and sorted(values) != expected:
        raise Reject("Missing or stale session")
    return values


def changes(old, new, endpoint):
    days = sorted(old.keys() & new.keys())
    if endpoint != "eod":
        return [d for d in sorted(old.keys() | new.keys()) if old.get(d) != new.get(d)]
    if len(days) < 2:
        # Preserve fresh evidence after a prolonged outage, but require manual review.
        return None
    revised = {d for d in days if old[d][:-1] != new[d][:-1]}
    for prev, day in zip(days, days[1:]):
        delta = abs(old[day][-1]/old[prev][-1] - new[day][-1]/new[prev][-1])
        if delta > Decimal("0.0001"):
            revised.add(day)
    return sorted(revised)


def compare(previous, name, kind, data, expected):
    if previous is None:
        return []
    meta = read(previous / "receipt.json")
    raw = (previous / name).read_bytes()
    if sha(raw) != meta["files"][name]["sha256"]:
        raise Reject("Prior archive checksum mismatch")
    old = normalize(raw, kind, meta["sessions"], meta["today"])
    if kind != "eod":
        first, last = max(expected[0], meta["sessions"][0]), min(expected[-1], meta["sessions"][-1])
        old = {d: v for d, v in old.items() if first <= d <= last}
        data = {d: v for d, v in data.items() if first <= d <= last}
    return changes(old, data, kind)


def verify(folder, previous):
    """Recheck the receipt, all originals and the evidence behind review flags."""
    try:
        meta = read(folder / "receipt.json")
        started = read(folder / "started.json")
        began = datetime.fromisoformat(started["started"])
        completed = datetime.fromisoformat(meta["completed"])
        start, cutoff = window(began)
        if (folder.name != str(start.date()) or not start <= began <= completed <= cutoff
                or datetime.fromisoformat(started["deadline"]) != cutoff
                or meta["today"] != str(began.astimezone(NY).date())):
            raise Reject("Receipt outside its collection window")
        if any((folder / name).exists() for name in ("failure.json", "missed.json")):
            raise Reject("Conflicting week outcomes")
        if not isinstance(meta["code"], str) or len(bytes.fromhex(meta["code"])) != 32:
            raise Reject("Invalid collector fingerprint")
        if (meta["source"] != "EODHD" or meta["purpose"] != "secondary_review"
                or meta["previous"] != (previous.name if previous else None)):
            raise Reject("Unexpected source or prior batch")
        dates = sessions(date.fromisoformat(meta["today"]), start.date())
        if meta["sessions"] != dates or meta["calendar"] != CALENDAR_SHA256:
            raise Reject("Receipt calendar mismatch")
        if len(meta["files"]) != len(SYMBOLS) * len(ENDPOINTS):
            raise Reject("Incomplete batch")
        flags = []
        last_received = began
        for symbol in SYMBOLS:
            for kind in ENDPOINTS:
                name = f"{symbol}-{kind}.json"
                item = meta["files"][name]
                raw = (folder / name).read_bytes()
                if sha(raw) != item["sha256"]:
                    raise Reject("Archive checksum mismatch")
                received = datetime.fromisoformat(item["received"])
                if not last_received <= received <= completed:
                    raise Reject("Inconsistent retrieval time")
                last_received = received
                data = normalize(raw, kind, dates, meta["today"])
                end = meta["today"] if kind == "splits" else dates[-1]
                if (item["rows"] != len(data) or item["first"] != dates[0]
                        or item["through"] != end):
                    raise Reject("Request metadata mismatch")
                revised = compare(previous, name, kind, data, dates)
                if revised != item["revised"]:
                    raise Reject("Revision mismatch")
                if needs_review(kind, data, revised):
                    flags.append(name)
        status = "review" if flags else "collected"
        if meta["flags"] != flags or meta["status"] != status:
            raise Reject("Review outcome mismatch")
        return status
    except Reject:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, IndexError):
        raise Reject("Unreadable or incomplete archive") from None


def needs_review(kind, data, revised):
    return bool(revised is None or revised or (kind == "splits" and data) or (kind == "div" and not data))


def capture(root, folder, previous, start, cutoff, clock):
    if shutil.disk_usage(root).free < 5 * 2**30:
        raise Reject("Less than 5 GiB available")
    key = token()
    today = clock.astimezone(NY).date()
    dates = sessions(today, start.date())
    receipt = dict(source="EODHD", purpose="secondary_review", today=str(today),
                   previous=previous.name if previous else None, sessions=dates, files={},
                   code=sha(Path(__file__).read_bytes()), calendar=CALENDAR_SHA256)
    flags = []
    last_received = clock
    for symbol in SYMBOLS:
        for kind in ENDPOINTS:
            name = f"{symbol}-{kind}.json"
            end = str(today) if kind == "splits" else dates[-1]
            raw = fetch(root, symbol, kind, dates[0], end, key, cutoff)
            received = now()
            if not last_received <= received <= cutoff:
                raise Reject("Clock moved backwards or batch arrived late")
            last_received = received
            data = normalize(raw, kind, dates, str(today))
            write(folder / name, raw)
            revised = compare(previous, name, kind, data, dates)
            if needs_review(kind, data, revised):
                flags.append(name)
            receipt["files"][name] = dict(sha256=sha(raw), received=received, rows=len(data),
                                          first=dates[0], through=end, revised=revised)
    completed = now()
    if not last_received <= completed <= cutoff:
        raise Reject("Late batch")
    receipt.update(completed=completed, flags=flags, status="review" if flags else "collected")
    write(folder / "receipt.json", receipt)
    return receipt["status"]


def inspect_weeks(weeks, start, cutoff, clock, *, audit=False):
    existing = sorted(weeks.iterdir())
    for folder in existing:
        day = date.fromisoformat(folder.name)
        if day.weekday() != 5 or folder.name != str(day) or not folder.is_dir():
            raise Reject("Invalid week directory")
        if day > start.date():
            raise Reject("Clock precedes most recent batch")

    previous = None
    status = None
    if audit and not existing:
        raise Reject("Empty archive")
    week = date.fromisoformat(existing[0].name) if existing else start.date()
    through = date.fromisoformat(existing[-1].name) if audit else start.date()
    while week <= through:
        folder = weeks / str(week)
        if not audit:
            ensure_directory(folder)
        if (folder / "receipt.json").exists():
            status = verify(folder, previous)
            previous = folder
        elif (folder / "missed.json").exists():
            try:
                detected = datetime.fromisoformat(read(folder / "missed.json")["detected"])
                deadline = datetime.combine(week + DAY, datetime.min.time(), NY).replace(hour=18)
                if detected <= deadline or detected > clock:
                    raise Reject("Invalid missed-week timestamp")
            except (OSError, ValueError, KeyError, TypeError):
                raise Reject("Invalid missed-week marker") from None
        elif audit:
            raise Reject(f"Missing or incomplete batch {week}")
        elif week < start.date() or clock > cutoff:
            if not (folder / "missed.json").exists():
                write(folder / "missed.json", {"detected": clock})
                print(f"Missed batch {week}")
        week += 7 * DAY

    return previous, status


def collect(root, *, audit=False):
    clock = now()
    start, cutoff = window(clock)
    if clock < start:
        start, cutoff = start - 7 * DAY, cutoff - 7 * DAY
    weeks = root / "weeks"
    if not audit:
        ensure_directory(weeks)
    previous, status = inspect_weeks(weeks, start, cutoff, clock, audit=audit)
    if audit:
        if previous is None:
            raise Reject("No verified batch")
        return f"verified archive, latest completed week {previous.name} ({status})"
    current = weeks / str(start.date())
    if previous == current:
        return "already collected (review)" if status == "review" else "already collected"
    if clock > cutoff or (current / "missed.json").exists():
        raise Reject("Batch missed")
    if any(current.iterdir()):
        raise Reject("Incomplete prior attempt, review required")
    write(current / "started.json", dict(started=clock, deadline=cutoff))
    try:
        return capture(root, current, previous, start, cutoff, clock)
    except Exception as error:
        reason = str(error) if isinstance(error, Reject) else "Invalid response or operational error"
        if not (current / "receipt.json").exists():
            write(current / "failure.json", dict(at=now(), reason=reason))
        raise


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path, metavar="STATE_DIRECTORY",
                        help="Verify a private archive offline, without writing or fetching")
    args = parser.parse_args()
    if args.verify:
        print("EODHD secondary feed:", collect(args.verify, audit=True))
        return
    root = Path(os.environ["STATE_DIRECTORY"])
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print("EODHD secondary feed:", collect(root))


if __name__ == "__main__":
    try:
        main()
    except Reject as error:
        sys.exit(str(error))
    except Exception:
        sys.exit("Collector failed. Check private receipt and service status.")
