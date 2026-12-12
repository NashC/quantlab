"""Content-addressed export storage and common-session revision checks."""

import os
import tomllib
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from tempfile import NamedTemporaryFile

from quantlab.calendar import xnys
from quantlab.codec import digest
from quantlab.contracts import DecisionSession
from quantlab.records import _sync
from quantlab.signal import trend_decisions


def store(home, files):
    root = home / "objects"
    root.mkdir(mode=0o700, exist_ok=True)
    hashes = {}
    for name, body in files.items():
        key = digest(body)
        path = root / key
        if not path.exists():
            with NamedTemporaryFile(dir=root) as tmp:
                tmp.write(body)
                tmp.flush()
                os.fsync(tmp.fileno())
                try:
                    os.link(tmp.name, path)
                except FileExistsError:
                    pass
                _sync(root)
        if path.read_bytes() != body:
            raise ValueError("Content store hash mismatch")
        hashes[name] = key
    return hashes


def load(home, hashes):
    files = {}
    for name, key in hashes.items():
        if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
            raise ValueError("Bad object key")
        body = (home / "objects" / key).read_bytes()
        if key != digest(body):
            raise ValueError("Content store hash mismatch")
        files[name] = body
    return files


def check_times(files, received, frozen):
    config = tomllib.loads(files["bundle.toml"].decode())
    retrieved = config.get("retrieved_at_utc")
    if (not isinstance(retrieved, datetime) or retrieved.utcoffset() != timedelta(0)
            or not frozen < retrieved <= received):
        raise ValueError("Supply the UTC retrieval time for a fresh post-freeze pair")
    published = config.get("published_at_utc")
    if published is not None and (not isinstance(published, datetime) or published.utcoffset() != timedelta(0)
                                  or published > retrieved):
        raise ValueError("Publication must precede retrieval")
    return published


def overlap(old, new, settings):
    """Compare returns between consecutive common closes, and every warmed weekly signal."""
    left, right = ({(b.session, b.symbol): b for b in data.bars} for data in (old, new))
    days = sorted(d for d, s in left.keys() & right.keys() if s == "SPY")
    if len(days) < 2:
        raise ValueError("Insufficient overlapping history")
    largest = Decimal(0)
    with localcontext(prec=60):
        for symbol in ("SPY", "BIL"):
            previous = None
            for day in days:
                a, b = left[day, symbol], right[day, symbol]
                fields = ("raw_open", "raw_high", "raw_low", "raw_close", "raw_volume_shares")
                if any(getattr(a, f) != getattr(b, f) for f in fields):
                    raise ValueError(f"Raw overlap revision for {symbol} on {day}")
                if previous:
                    x, y = previous
                    delta = abs(a.adjusted_close / x.adjusted_close - b.adjusted_close / y.adjusted_close)
                    largest = max(largest, delta)
                    if delta > Decimal("0.0001"):
                        raise ValueError(f"Adjusted return revision for {symbol} on {day}")
                previous = a, b
    calendar = xnys(days[0], days[-1])
    eligible = []
    for day in days:
        following = calendar.next_session(day).date()
        if following <= day + timedelta(days=6-day.weekday()):
            continue
        if all(sum(b.symbol == "SPY" and b.session <= day for b in data.bars) >= settings.lookback_sessions
               for data in (old, new)):
            eligible.append(DecisionSession(day, datetime.combine(day, datetime.min.time(), UTC), following))
    for a, b in zip(trend_decisions(old.bars, eligible, settings),
                    trend_decisions(new.bars, eligible, settings), strict=True):
        if a.target_symbol != b.target_symbol:
            raise ValueError(f"Changed eligible target at {a.schedule.signal_session}")
    return dict(previous_snapshot=old.manifest.snapshot_sha256, shared_sessions=len(days),
                max_return_difference=largest, checked_signals=[s.signal_session for s in eligible])
