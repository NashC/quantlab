"""One explicitly requested historical response via the installed Pi account. No timer."""

import http.client
import json
import os
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import collect as c
import daily
import universe

# Historical requests only. Neither the daily schedule nor one-time exceptions expand.
ARCHIVE_ONLY = frozenset((
    "XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY",
    "XBI", "XHB", "XME", "XOP", "XRT", "KRE", "KBE", "XSD", "XTN", "XPH", "XAR",
    "XHS", "XHE", "XSW", "XTL", "KIE", "KCE",
))

# Exact first-close targets for the one-time extension. BIL already has full coverage.
INCEPTION = {
    "SPY": "1993-01-29", "QQQ": "1999-03-10", "IWM": "2000-05-26",
    "EFA": "2001-08-17", "TLT": "2002-07-26", "IEF": "2002-07-26",
    "EEM": "2003-04-11", "VNQ": "2004-09-29", "GLD": "2004-11-18",
}


def _completed(path, purpose, day, count, quota):
    """A stray file must not release capacity reserved for a scheduled collection."""
    if not path.exists() and not path.is_symlink():
        return False
    if path.is_symlink() or not path.is_file():
        raise c.Reject("Invalid scheduled receipt")
    receipt = c.read(path)
    if (receipt.get("source") != "EODHD" or receipt.get("purpose") != purpose
            or receipt.get("status") not in ("collected", "review") or receipt.get("today") != str(day)):
        raise c.Reject("Invalid scheduled receipt")
    charged = set()
    for name, meta in receipt["files"].items():
        if purpose == "rotating_actions" and name.endswith("-eod.json"):
            continue  # Reused primary price, never a third supplemental call.
        stamp = datetime.fromisoformat(meta["attempts"][-1])
        if stamp.date() != day or stamp not in quota.times:
            raise c.Reject("Scheduled call missing from ledger")
        charged.add(stamp)
    if len(charged) != count:
        raise c.Reject("Incomplete scheduled receipt")
    return True


def budget(root, quota, clock):
    """Leave weekday capacity for the daily and rotating jobs, and weekend capacity for weekly."""
    day = clock.date()
    if day.weekday() < 5:
        protected = len(universe.PLAN) + 2
        if _completed(root / "days" / str(day) / "receipt.json", "secondary_review", day, len(universe.PLAN), quota):
            protected -= len(universe.PLAN)
        if _completed(root / "actions" / str(day) / "receipt.json", "rotating_actions", day, 2, quota):
            protected -= 2
    else:
        saturday = day - timedelta(days=day.weekday() - 5)
        protected = 0 if (root / "weeks" / str(saturday) / "receipt.json").is_file() else 6
    status = quota.status()
    if status["utc_day"] != str(day):
        raise c.Reject("UTC day changed")
    remaining = min(status["remaining"], status["remaining_units"])
    return dict(utc_day=str(day), protected=protected, remaining=remaining,
                subscription=status.get("subscription"),
                available=max(0, remaining - protected), next_allowed_at=status["next_allowed_at"])


def _frame(meta, raw):
    return json.dumps(meta, sort_keys=True, separators=(",", ":")).encode() + b"\n" + raw


def _save(path, frame):
    """Keep just the latest successful response per batch, including its original reservation."""
    c.ensure_directory(path.parent)
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as tmp:
        tmp.write(c.sha(frame).encode() + b"\n" + frame)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    c.sync_directory(path.parent)


def _resume(path, request, previous, quota):
    if path.parent.is_symlink() or path.is_symlink():
        raise c.Reject("Invalid history cache path")
    if not path.exists():
        if previous != "-":
            raise c.Reject("Missing historical response cache")
        return None
    if not path.is_file() or path.stat().st_size > c.LIMIT + 2048:
        raise c.Reject("Invalid history cache")
    checksum, _, frame = path.read_bytes().partition(b"\n")
    if c.sha(frame).encode() != checksum:
        raise c.Reject("Damaged history cache")
    header, _, raw = frame.partition(b"\n")
    info = json.loads(header)
    if datetime.fromisoformat(info["reserved"]) not in quota.times or c.sha(raw) != info["sha256"]:
        raise c.Reject("Cached response has no matching evidence")
    if info["request"] == request:
        return dict(info, replayed=True), raw
    if previous != c.sha(frame):
        raise c.Reject("Historical batch is out of sequence")
    return None


def handle(root, request):
    backfill = "budget"
    if request != "budget":
        batch, previous, symbol, kind, first, through = request.split()
        start, end = date.fromisoformat(first), date.fromisoformat(through)
        if (not re.fullmatch("[0-9a-f]{32}", batch) or not re.fullmatch("-|[0-9a-f]{64}", previous)
                or (symbol not in universe.SYMBOLS and symbol not in ARCHIVE_ONLY) or kind not in c.ENDPOINTS
                or str(start) != first or str(end) != through or not date(1993, 1, 1) <= start < end):
            raise c.Reject("Invalid request")
        backfill = None
        if through == "2026-12-11":
            if symbol in {"EEM", "EFA", "GLD", "TLT", "VNQ"} and first == "2007-05-30":
                backfill = "historian_backfill"
            elif first == INCEPTION.get(symbol):
                backfill = "historian_inception"
    with c.account(root, backfill=backfill) as quota:
        clock = c.now()
        today = clock.astimezone(c.NY).date()
        daily.check_activation(root, today)
        if request != "budget":
            path = root / "history-cache" / batch
            replay = _resume(path, request, previous, quota)
            if replay:
                return replay
        info = budget(root, quota, clock)
        if request == "budget" or not info["available"] or (symbol in ARCHIVE_ONLY and not info["subscription"]):
            return dict(status="budget", **info), b""
        if end > today or (end == today and clock.astimezone(c.NY).hour < 16):
            raise c.Reject("Use a completed close")
        # Never let a pacing wait or a response straddle the UTC reset.
        cutoff = datetime.combine(clock.date() + c.DAY, datetime.min.time(), UTC) - timedelta(seconds=60)
        quota.preflight(1, cutoff)
        key = c.token()
        stamp = quota.reserve(cutoff=cutoff, not_before=clock)
        try:
            status, retry, data = c.request(symbol, kind, first, through, key)
        except (OSError, http.client.HTTPException):
            quota.defer(10)
            raise c.Reject("Transport failed") from None
        if status == 429 or 500 <= status < 600:
            try:
                delay = c.backoff(retry, 0)
            except c.Reject:
                quota.defer(10)
                raise
            quota.defer(delay)
        if status != 200:
            return dict(status="http", code=status), b""
        received = c.now()
        if received < stamp or received.date() != stamp.date():
            raise c.Reject("Response clock changed")
        info = dict(status="ok", request=request, reserved=stamp.isoformat(),
                    received=received.isoformat(), sha256=c.sha(data))
        _save(path, _frame(info, data))
        return info, data


if __name__ == "__main__":
    try:
        line = sys.stdin.buffer.readline(256)
        if len(line) >= 256 or not line.endswith(b"\n"):
            raise c.Reject("Invalid request")
        header, body = handle(Path(os.environ["STATE_DIRECTORY"]), line[:-1].decode("ascii"))
        sys.stdout.buffer.write(_frame(header, body))
    except Exception:
        # Never print transport exceptions, provider messages, URLs or credentials.
        sys.exit("Historical request stopped. Check Pi deployment, clock and ledger.")
