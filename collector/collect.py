"""Private weekly EODHD snapshots for feed qualification. Python 3.13, no dependencies."""
import argparse
import fcntl
import hashlib
import http.client
import json
import os
import re
import shutil
import stat
import sys
import time
from bisect import bisect_left, bisect_right
from contextlib import contextmanager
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
DAILY_LIMIT = 18
MAX_PAID_LIMIT = 500
LEGACY_PAID_LIMIT = 200
MAX_PAID_UNITS = 80_000
MAX_HISTORIAN_BATCH = 400
SUBSCRIPTION = Path(__file__).with_name("subscription.json")
MINUTE_LIMIT = 10
SPACING = timedelta(seconds=6.1)
# Six calls from the Mac qualification shared the first UTC day's allowance.
PRIOR_USAGE = {date(2026, 12, 12): 6}
# Two separately scoped Historian batches. Keep these rules for archived calls.
BACKFILL_DAY = date(2026, 12, 13)
BACKFILLS = (
    (18, 33, "historian_backfill"),
    (33, 60, "historian_inception"),
)


def backfill_window(day, index):
    if day == BACKFILL_DAY:
        for start, end, purpose in BACKFILLS:
            if start <= index < end:
                return end, purpose
    return DAILY_LIMIT, None


class Reject(Exception):
    """Only fixed messages and non-sensitive metadata may be logged."""


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Reject("Duplicate quota field")
    return result


def validate_subscription(policy):
    """Only the configured Historian term can raise the free local ceiling."""
    try:
        starts = date.fromisoformat(policy["starts"])
        expires = date.fromisoformat(policy["expires"])
        limit = policy["local_limit"]
        batch = policy.get("max_batch", 1)
        ceiling = LEGACY_PAID_LIMIT
        if "policy_version" in policy:
            if type(policy["policy_version"]) is not int or policy["policy_version"] != 2:
                raise Reject("Invalid quota subscription")
            ceiling = MAX_PAID_LIMIT
        if (set(policy) - {"max_batch", "policy_version"} == {"tier", "starts", "expires", "local_limit"}
                and type(batch) is int and 1 <= batch <= MAX_HISTORIAN_BATCH
                and policy["tier"] == "historian" and type(limit) is int
                and DAILY_LIMIT < limit <= ceiling and starts < expires
                and str(starts) == policy["starts"] and str(expires) == policy["expires"]):
            return policy
    except (KeyError, TypeError, ValueError):
        pass
    raise Reject("Invalid quota subscription")


def load_subscription():
    """Read the optional root-installed policy, never one from the writable ledger."""
    try:
        fd = os.open(SUBSCRIPTION, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            meta = os.fstat(fd)
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != 0
                    or meta.st_mode & 0o022 or meta.st_size > 1024):
                raise Reject("Unsafe quota subscription")
            return validate_subscription(json.loads(source.read(), object_pairs_hook=_unique_keys))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise Reject("Unreadable quota subscription") from None


def _active(policy, day):
    return policy is not None and policy["starts"] <= str(day) < policy["expires"]


def call_order(path):
    """Keep the original two-digit names and order slot 100 after slot 99."""
    try:
        day, slot = path.name.rsplit("-", 1)
        index = int(slot)
        if 0 <= index < MAX_PAID_LIMIT and slot == f"{index:02}":
            return day, index
    except ValueError:
        pass
    raise Reject("Invalid quota filename")


def reservation_bytes(stamp, subscription, batch=None):
    record = dict(reserved=stamp, subscription=subscription)
    if batch is not None:
        record["batch"] = batch
    return json.dumps(record, indent=2, sort_keys=True).encode()


def validate_reservation(record, day, index):
    """Replay using the terms recorded at reservation time, even after downgrade."""
    try:
        stamp = datetime.fromisoformat(record["reserved"])
    except (ValueError, KeyError, TypeError):
        raise Reject("Unreadable quota reservation") from None
    if stamp.utcoffset() != timedelta(0) or stamp.date() != day or index < 0:
        raise Reject("Invalid quota history")
    used = index + PRIOR_USAGE.get(day, 0)
    if "subscription" in record:
        policy = validate_subscription(record["subscription"])
        if "batch" in record:
            batch = record["batch"]
            if (not isinstance(batch, dict) or set(batch) != {"units", "jobs_sha256"}
                    or type(batch["units"]) is not int
                    or not 2 <= batch["units"] <= policy.get("max_batch", 1)
                    or not isinstance(batch["jobs_sha256"], str)
                    or not re.fullmatch("[0-9a-f]{64}", batch["jobs_sha256"])):
                raise Reject("Invalid Historian batch")
        if (set(record) - {"batch"} != {"reserved", "subscription"} or not _active(policy, day)
                or used >= policy["local_limit"]):
            raise Reject("Invalid quota history")
    elif used >= DAILY_LIMIT:
        _, purpose = backfill_window(day, index)
        if not purpose or record != {"reserved": record["reserved"], "purpose": purpose}:
            raise Reject("Invalid quota history")
    elif set(record) != {"reserved"}:
        raise Reject("Invalid quota history")
    return stamp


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


class Quota:
    """A single locked account ledger. Acquire through account() for each job."""

    def __init__(self, root, lock, *, backfill=None):
        self.lock = lock
        self.backfill = backfill
        self.subscription = load_subscription() if lock is not None else None
        self.calls = root / "calls"
        self.checkpoint = root / ".quota.json"
        self.counts = {}
        self.units = {}
        self.times = []
        self.digest = hashlib.sha256()
        self.retry_at = None
        if self.calls.is_symlink() or (self.calls.exists() and not self.calls.is_dir()):
            raise Reject("Invalid quota directory")
        paths = sorted(self.calls.iterdir(), key=call_order) if self.calls.exists() else []
        # The marker covers a prefix. A crash after publishing a call can leave
        # extra charged slots, but a previously confirmed slot must never vanish.
        marker = {}
        count = 0
        if self.checkpoint.exists() or self.checkpoint.is_symlink():
            try:
                if not stat.S_ISREG(self.checkpoint.lstat().st_mode):
                    raise Reject("Invalid quota checkpoint")
                marker = read(self.checkpoint)
                count = marker["count"]
                if type(count) is not int or not 0 < count <= len(paths):
                    raise Reject("Incomplete quota history at checkpoint")
                if marker["retry_at"] is not None:
                    self.retry_at = datetime.fromisoformat(marker["retry_at"])
                    if self.retry_at.utcoffset() != timedelta(0):
                        raise Reject("Invalid quota checkpoint")
            except (OSError, ValueError, TypeError, KeyError):
                raise Reject("Unreadable quota checkpoint") from None
        for i, path in enumerate(paths, 1):
            self._load(path)
            if i == count and marker.get("digest") != self.digest.hexdigest():
                raise Reject("Quota checkpoint mismatch")
        self._check_receipts(root)

    def _check_receipts(self, root):
        # Legacy archives and restored exports may have no local checkpoint.
        for path in (root / "weeks").glob("*/receipt.json"):
            try:
                start = datetime.fromisoformat(read(path.parent / "started.json")["started"])
                end = datetime.fromisoformat(read(path)["completed"])
                attempts = bisect_right(self.times, end) - bisect_left(self.times, start)
            except (OSError, ValueError, TypeError, KeyError):
                raise Reject("Invalid quota receipt") from None
            if attempts < len(SYMBOLS) * len(ENDPOINTS):
                raise Reject("Insufficient quota history for completed week")

    def _save(self):
        marker = dict(count=len(self.times), digest=self.digest.hexdigest(),
                      retry_at=self.retry_at.isoformat() if self.retry_at else None)
        with NamedTemporaryFile(dir=self.checkpoint.parent, delete_on_close=False) as tmp:
            tmp.write(json.dumps(marker, sort_keys=True).encode())
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(tmp.name, self.checkpoint)
        sync_directory(self.checkpoint.parent)

    def _record(self, at, data, units):
        day = at.date()
        self.counts[day] = self.counts.get(day, 0) + 1
        self.units[day] = self.units.get(day, 0) + units
        self.times.append(at)
        self.digest.update(hashlib.sha256(data).digest())

    def _load(self, path):
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                raise Reject("Invalid quota file")
            data = path.read_bytes()
            record = json.loads(data, object_pairs_hook=_unique_keys)
            day, index = call_order(path)
            day = date.fromisoformat(day)
        except (OSError, ValueError):
            raise Reject("Unreadable quota reservation") from None
        at = validate_reservation(record, day, index)
        if (index != self.counts.get(day, 0) or path.name != f"{day}-{index:02}"
                or (self.times and at <= self.times[-1])):
            raise Reject("Invalid quota history")
        self._record(at, data, record.get("batch", {}).get("units", 1))
        if self.units[day] + PRIOR_USAGE.get(day, 0) > MAX_PAID_UNITS:
            raise Reject("Invalid quota history: daily paid call limit exceeded")

    def _clock(self):
        if self.lock is None or self.lock.closed:
            raise Reject("Quota lock released")
        clock = now()
        if self.times and clock < self.times[-1]:
            raise Reject("Clock moved backwards")
        return clock

    def _earliest(self, clock):
        earliest = max(clock, self.retry_at or clock)
        if self.times:
            earliest = max(earliest, self.times[-1] + SPACING)
            # Imported reservations may have been spaced more tightly.
            if len(self.times) >= MINUTE_LIMIT:
                earliest = max(earliest, self.times[-MINUTE_LIMIT] + timedelta(minutes=1))
        return earliest

    def _limit(self, day):
        if _active(self.subscription, day):
            return self.subscription["local_limit"]
        end, purpose = backfill_window(day, self.counts.get(day, 0))
        if purpose and self.backfill in (purpose, "budget"):
            return end
        return DAILY_LIMIT

    def status(self):
        clock = self._clock()
        day = clock.date()
        reserved = self.counts.get(day, 0)
        prior = PRIOR_USAGE.get(day, 0)
        limit = self._limit(day)
        remaining = max(0, limit - prior - reserved)
        policy = self.subscription.copy() if _active(self.subscription, day) else None
        units = self.units.get(day, 0)
        remaining_units = MAX_PAID_UNITS - prior - units if policy else remaining
        earliest = self._earliest(clock)
        if not remaining or not remaining_units:
            earliest = max(earliest, datetime.combine(day + DAY, datetime.min.time(), UTC))
        return dict(utc_day=str(day), provider_limit=100_000 if policy or day == BACKFILL_DAY else 20,
                    local_limit=limit, subscription=policy,
                    reserved=reserved, prior_usage=prior, remaining=remaining,
                    reserved_units=units, remaining_units=remaining_units,
                    next_allowed_at=earliest.isoformat())

    def _index(self, day):
        index = self.counts.get(day, 0)
        if self.backfill == "budget" or index + PRIOR_USAGE.get(day, 0) >= self._limit(day):
            raise Reject("Local daily quota exhausted")
        return index

    def defer(self, seconds):
        """Share provider backoff across attempts, jobs and process restarts."""
        clock = self._clock()
        if not self.times:
            raise Reject("Missing quota reservation")
        self.retry_at = max(self.retry_at or clock, clock + timedelta(seconds=seconds))
        self._save()

    def _ready(self, clock, cutoff):
        earliest = self._earliest(clock)
        if cutoff is not None and earliest >= cutoff:
            raise Reject("Request deadline elapsed")
        if earliest - clock > timedelta(seconds=180):
            raise Reject("Retry-After exceeds run budget")
        return earliest

    def preflight(self, attempts, cutoff):
        status = self.status()
        if min(status["remaining"], status["remaining_units"]) < attempts:
            raise Reject("Insufficient daily quota for batch")
        # Even instantaneous responses cannot finish faster than reservation pacing.
        self._ready(self._clock(), cutoff - (attempts - 1) * SPACING)

    def reserve(self, *, cutoff=None, not_before=None, batch=None):
        """Charge one attempt before sending. Never refund or reuse a reservation."""
        clock = self._clock()
        if not_before is not None and clock < not_before:
            raise Reject("Clock moved backwards before reservation")
        self._index(clock.date())
        earliest = self._ready(clock, cutoff)
        if clock < earliest:
            time.sleep((earliest - clock).total_seconds())
            clock = self._clock()
            if clock < earliest:
                raise Reject("Quota pacing interrupted")
        if cutoff is not None and clock >= cutoff:
            raise Reject("Request deadline elapsed")
        day = clock.date()
        index = self._index(day)
        units = 1
        if _active(self.subscription, day):
            body = reservation_bytes(clock.isoformat(), self.subscription, batch)
            if batch is not None:
                validate_reservation(json.loads(body), day, index)
                units = batch["units"]
            if self.units.get(day, 0) + PRIOR_USAGE.get(day, 0) + units > MAX_PAID_UNITS:
                raise Reject("Local daily paid call limit exhausted")
        else:
            if batch is not None:
                raise Reject("Paid subscription required for Historian batch")
            record = {"reserved": clock.isoformat()}
            if index >= DAILY_LIMIT:
                record["purpose"] = self.backfill
            body = json.dumps(record, indent=2).encode()
        ensure_directory(self.calls)
        write(self.calls / f"{day}-{index:02}", body)
        self._record(clock, body, units)
        self.retry_at = None
        self._save()
        published = self._clock()
        if published.date() != day:
            raise Reject("UTC day changed while reserving")
        if cutoff is not None and published >= cutoff:
            raise Reject("Request deadline elapsed")
        return clock


@contextmanager
def account(root, *, backfill=None):
    """Serialize jobs with one another and the exporter's shared archive lock."""
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield Quota(root, lock, backfill=backfill)


def reserve(root):
    """Reserve one attempt for an external caller using this account."""
    tomorrow = datetime.combine(now().date() + DAY, datetime.min.time(), UTC)
    with account(root) as quota:
        stamp = quota.reserve(cutoff=tomorrow)
        status = quota.status()
        if status["utc_day"] != str(stamp.date()):
            raise Reject("UTC day changed while reserving")
        return dict(status, reserved_at=stamp.isoformat())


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
    if not header:
        return delay
    header = header.strip()
    try:
        if header.isdecimal():
            seconds = int(header)
        else:
            until = parsedate_to_datetime(header)
            if until.tzinfo is None:
                until = until.replace(tzinfo=UTC)
            seconds = (until - now()).total_seconds()
        # Validate representability before attempting to persist the cooldown.
        now() + timedelta(seconds=seconds)
    except (TypeError, ValueError, OverflowError):
        raise Reject("Invalid Retry-After header") from None
    return max(delay, seconds)


def fetch(quota, symbol, endpoint, first, last, key, cutoff, *, remaining=1, not_before=None):
    # A retry must leave at least one paced attempt for each subsequent endpoint.
    latest = cutoff - (remaining - 1) * SPACING
    for attempt in range(3):
        if remaining > 1:
            quota.preflight(remaining, cutoff)
        quota.reserve(cutoff=latest, not_before=not_before)
        try:
            status, retry, data = request(symbol, endpoint, first, last, key)
        except (TimeoutError, ConnectionResetError, http.client.IncompleteRead):
            status, retry = 504, None
        if status == 200:
            return data
        if status == 429 or 500 <= status < 600:
            try:
                delay = backoff(retry, attempt)
            except Reject:
                # Fail the job, but leave at least the ordinary delay for other callers.
                quota.defer(backoff(None, attempt))
                raise
            quota.defer(delay)
            if attempt < 2:
                continue
        raise Reject(f"{symbol} {endpoint} HTTP {status}")


def positive(value):
    x = Decimal(str(value))
    if not x.is_finite() or x <= 0 or abs(x.adjusted()) > 30:
        raise Reject("Invalid numeric field")
    return x


def _unique_fields(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise Reject("Duplicate JSON field")
    return values


def _dividend(row, include_dates):
    if row["currency"] != "USD":
        raise Reject("Unexpected distribution currency")
    amount = positive(row["unadjustedValue"])
    if not include_dates:
        return amount  # Weekly price and cash comparisons use scalar amounts.
    result = {"unadjustedValue": amount}
    for field in ("declarationDate", "recordDate", "paymentDate"):
        value = row.get(field)
        if value is not None:
            try:
                if date.fromisoformat(value).isoformat() != value:
                    raise ValueError
            except (TypeError, ValueError):
                raise Reject("Invalid dividend date") from None
        result[field] = value
    return result


def normalize(raw, kind, expected, today, *, include_dates=False):
    rows = json.loads(raw, parse_float=Decimal, object_pairs_hook=_unique_fields)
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
            values[day] = _dividend(row, include_dates)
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


def capture(root, quota, folder, previous, start, cutoff, clock):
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
            raw = fetch(quota, symbol, kind, dates[0], end, key, cutoff)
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
            ensure_directory(folder)
            if not (folder / "missed.json").exists():
                write(folder / "missed.json", {"detected": clock})
                print(f"Missed batch {week}")
        week += 7 * DAY

    return previous, status


def collect(root, *, audit=False):
    if audit:
        Quota(root, None)  # Validate archived reservations without creating a lock or checkpoint.
        return _collect(root, None)
    with account(root) as quota:
        return _collect(root, quota)


def _collect(root, quota):
    audit = quota is None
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
    if current.exists() and any(current.iterdir()):
        raise Reject("Incomplete prior attempt, review required")
    quota.preflight(len(SYMBOLS) * len(ENDPOINTS), cutoff)
    ensure_directory(current)
    write(current / "started.json", dict(started=clock, deadline=cutoff))
    try:
        return capture(root, quota, current, previous, start, cutoff, clock)
    except Exception as error:
        reason = str(error) if isinstance(error, Reject) else "Invalid response or operational error"
        if not (current / "receipt.json").exists():
            write(current / "failure.json", dict(at=now(), reason=reason))
        raise


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--verify", type=Path, metavar="STATE_DIRECTORY",
                       help="Verify a private archive offline, without writing or fetching")
    modes.add_argument("--quota", type=Path, metavar="STATE_DIRECTORY",
                       help="Show the shared UTC budget without spending a call")
    modes.add_argument("--reserve", type=Path, metavar="STATE_DIRECTORY",
                       help="Charge one external attempt without sending a request")
    args = parser.parse_args()
    if args.verify:
        print("EODHD secondary feed:", collect(args.verify, audit=True))
    elif args.quota:
        with account(args.quota) as quota:
            print(json.dumps(quota.status(), sort_keys=True))
    elif args.reserve:
        print(json.dumps(reserve(args.reserve), sort_keys=True))
    else:
        print("EODHD secondary feed:", collect(Path(os.environ["STATE_DIRECTORY"])))


if __name__ == "__main__":
    try:
        main()
    except Reject as error:
        sys.exit(str(error))
    except Exception:
        sys.exit("Collector failed. Check private receipt and service status.")
