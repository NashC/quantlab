"""Private, content-addressed history captures. No strategy or portfolio entry point."""

import fcntl
import json
import os
import re
from datetime import date, datetime
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.history_coverage import STARTS, coverage
from quantlab.history_sources import normalize, read_sources
from quantlab.history_validation import validate_history
from quantlab.records import _sync, now, record


def _directory(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Expected a regular history directory")
    return path


def _blob(directory, key):
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("Expected a full SHA-256 history ID")
    path = _directory(directory) / key
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing history object or unexpected link")
    data = path.read_bytes()
    if digest(data) != key:
        raise ValueError(f"History hash mismatch for {key}")
    return data


def _put(directory, data):
    key = digest(data)
    path = directory / key
    if not path.exists() and not path.is_symlink():
        with NamedTemporaryFile(dir=directory) as tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, path)
    if _blob(directory, key) != data:
        raise ValueError("History content collision")
    return key


def _build(provider, groups, through, observed):
    if observed.tzinfo is None or observed > now():
        raise ValueError("Invalid capture time")
    if not max(STARTS.values()) <= through <= observed.astimezone(NEW_YORK).date():
        raise ValueError("Use a cutoff between the latest fund start and today")
    calendar = xnys(date(1993, 1, 1), through)
    if not calendar.is_session(through) or calendar.session_close(through) > observed:
        raise ValueError("Use a completed XNYS session for --through")
    panels, sources, issues = {}, [], []
    seen = set()
    for files in groups:
        series, retrieved, volume = normalize(provider, files, observed)
        if not series or series.keys() & panels.keys():
            raise ValueError("Supply nonempty groups of distinct funds from a single provider")
        for symbol, panel in series.items():
            bars = panel["bars"]
            if not bars or date.fromisoformat(bars[-1]["date"]) > through:
                raise ValueError(f"Missing bars or data beyond the requested cutoff for {symbol}")
            last = date.fromisoformat(bars[-1]["date"])
            if date.fromisoformat(bars[0]["date"]).year < 1993:
                raise ValueError("Bar predates ETF universe")
            if calendar.is_session(last) and calendar.session_close(last) > retrieved:
                raise ValueError(f"{symbol} retrieval predates its final close")
            identity = tuple((row["date"], *(Decimal(row[k]) for k in ("open", "high", "low", "close", "volume")))
                             for row in bars)
            if identity in seen:
                raise ValueError("Repeated price and volume history across funds")
            seen.add(identity)
        panels.update(series)
        sources.append(dict(symbols=sorted(series), volume_basis=volume, retrieval_upper_bound_utc=retrieved.isoformat(),
                            files={name: digest(data) for name, data in files.items()}))
        if provider == "EODHD":
            receipt = json.loads(files["receipt.json"])
            if receipt.get("flags") or receipt.get("status") != "collected":
                issues.append("EODHD receipt requires review")
    if not panels:
        raise ValueError("No historical inputs")

    funds = {}
    common = {day.date() for day in calendar.sessions_in_range(max(STARTS.values()), through)}
    for symbol in STARTS:
        panel = panels.get(symbol)
        bars = panel["bars"] if panel else []
        dates = [date.fromisoformat(row["date"]) for row in bars]
        common.intersection_update(dates)
        span = coverage(symbol, dates, through=through)
        checks = None
        if panel:
            checks = validate_history(bars, panel["dividends"], panel["splits"])
            if panel["actions"] == "missing":
                # Empty event tables would imply zero payouts. Do not attest to that.
                checks = dict(status="UNVERIFIED", reason="missing action coverage")
        status = "PASS" if span["status"] == "PASS" and checks and checks["status"] == "PASS" else "REVIEW"
        funds[symbol] = dict(status=status, coverage=span, validation=checks,
                             actions=panel["actions"] if panel else None)
    status = "REVIEW" if issues or any(v["status"] != "PASS" for v in funds.values()) else "PASS"
    manifest = dict(schema=1, purpose="historical_quality_only", provider=provider,
                    funds_present=len(panels), funds_passing=sum(f["status"] == "PASS" for f in funds.values()),
                    observed_at_utc=observed.isoformat(), through=through.isoformat(),
                    calendar="XNYS", calendar_version=version("exchange-calendars"),
                    common_sessions=len(common), common_first=min(common).isoformat() if common else None,
                    common_last=max(common).isoformat() if common else None,
                    sources=sources, issues=issues, status=status, funds=funds,
                    normalized_sha256=digest(json_bytes(panels)))
    return manifest, panels


def capture(home, provider, folders, through, issuer=None):
    if not 1 <= len(folders) <= len(STARTS) or (provider == "EODHD" and len(folders) != 1):
        raise ValueError("Use up to ten distinct export groups or a single EODHD receipt")
    groups = [read_sources(provider, folder, issuer) for folder in folders]
    manifest, panels = _build(provider, groups, through, now())
    key = digest(json_bytes(manifest))
    root = home / "history"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    _directory(root)
    with os.fdopen(os.open(root / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        objects, captures = root / "objects", root / "snapshots"
        for directory in (objects, captures):
            directory.mkdir(mode=0o700, exist_ok=True)
            _directory(directory)
        for files in groups:
            for data in files.values():
                _put(objects, data)
        _put(objects, json_bytes(panels))
        _sync(objects)
        _sync(root)
        # Exclusive publication is the commit point. Unreferenced objects are never visible as captures.
        record(captures / key, manifest)
    return key, manifest


def verify(home, key):
    root = _directory(home / "history")
    raw = _blob(root / "snapshots", key)
    manifest = json.loads(raw)
    groups = [{name: _blob(root / "objects", sha) for name, sha in source["files"].items()}
              for source in manifest["sources"]]
    stored = _blob(root / "objects", manifest["normalized_sha256"])
    rebuilt, panels = _build(manifest["provider"], groups, date.fromisoformat(manifest["through"]),
                             datetime.fromisoformat(manifest["observed_at_utc"]))
    if json_bytes(rebuilt) != raw or json_bytes(panels) != stored:
        raise ValueError("History replay differs from the original capture")
    return manifest


def arguments(commands):
    actions = commands.add_parser("history", help="Audit private ETF history offline").add_subparsers(
        dest="action", required=True)
    add = actions.add_parser("import", help="Capture and check one provider vintage")
    source = add.add_mutually_exclusive_group(required=True)
    source.add_argument("--marilux", type=Path, action="append", help="Paired export folder, repeat for disjoint groups")
    source.add_argument("--eodhd", type=Path, help="Receipt folder with local EODHD JSON responses")
    add.add_argument("--issuer", type=Path, help="State Street SPY/BIL evidence folder for Marilux")
    add.add_argument("--through", required=True, type=date.fromisoformat)
    actions.add_parser("list", help="List SHA-256 verified manifests")
    actions.add_parser("verify", help="Recompute a complete capture").add_argument("snapshot")


def run(args, home):
    if args.action == "list":
        root = home / "history"
        if not root.exists() and not root.is_symlink():
            return
        directory = _directory(_directory(root) / "snapshots")
        for path in sorted(directory.iterdir()):
            if path.name.startswith("tmp") and path.is_file() and not path.is_symlink():
                continue  # record() can have an unpublished temporary file during a concurrent import.
            entry = json.loads(_blob(directory, path.name))
            print(path.name, entry["observed_at_utc"], entry["provider"], entry["through"], entry["status"])
        return
    if args.action == "import":
        provider = "Marilux" if args.marilux else "EODHD"
        key, manifest = capture(home, provider, args.marilux or [args.eodhd], args.through, args.issuer)
    else:
        key = args.snapshot
        manifest = verify(home, key)
    print(json_bytes(dict(snapshot=key, **manifest)).decode(), end="")
