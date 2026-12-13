"""Offline selection and validation of owner-provided daily export groups."""

import csv
import tomllib
from dataclasses import asdict, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from importlib.metadata import version
from io import BytesIO, StringIO
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from zipfile import ZipFile, ZipInfo

from quantlab.calendar import NEW_YORK, weekly_schedule, xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import (
    SCHEMA_VERSION, DataKind, DecisionSession, SessionBar, SnapshotManifest, SourceRow, ValidatedDataset,
)
from quantlab.validate import validate_actions, validate_bar, validate_coverage

STARTS = {"SPY": date(2007, 1, 3), "BIL": date(2007, 7, 2)}
BIL_INCEPTION = date(2007, 5, 25)
FIRST_SIGNAL = date(2008, 1, 4)
LAST_MARK = date(2015, 12, 31)

EXPORT_SETTINGS = {
    "provider": "Marilux", "frequency": "daily", "session": "regular",
    "timezone": "America/New_York", "currency": "USD", "volume_basis": "as_traded_shares",
    "raw_adjustment": "unadjusted", "adjusted_adjustment": "splits_and_dividends",
}

PRICE_FIELDS = ("open", "high", "low", "close", "volume")


def read_bundle(
    path: Path, received: datetime, *, registered_at: datetime | None = None,
) -> dict[str, bytes]:
    manifest_path = path / "bundle.toml"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("Use a regular bundle.toml inside the bundle directory")
    manifest = manifest_path.read_bytes()
    config = tomllib.loads(manifest.decode("utf-8"))
    _check_settings(config)
    retrieved = _retrieval_time(config, received)
    if registered_at is not None and retrieved < registered_at:
        raise ValueError("Development exports must be obtained after registration")
    names = _export_names(config)
    if any((path / name).is_symlink() or not (path / name).is_file() for name in names):
        raise ValueError("Use regular files inside the bundle directory")
    return {"bundle.toml": manifest, **{name: (path / name).read_bytes() for name in names}}


def _export_names(config: dict) -> tuple[str, str]:
    names = config["raw_file"], config["adjusted_file"]
    if any(
        not isinstance(name, str) or Path(name).name != name or name.startswith(".")
        or Path(name).suffix.lower() not in {".csv", ".zip"} for name in names
    ) or names[0] == names[1]:
        raise ValueError("Use two distinct local CSV or ZIP filenames in bundle.toml")
    return names


def select_development(files: dict[str, bytes]) -> tuple[dict[str, bytes], dict]:
    """Prepare bounded copies without evaluating full-history prices."""
    manifest = files["bundle.toml"]
    config = tomllib.loads(manifest.decode("utf-8"))
    selected_files = {"bundle.toml": manifest}
    sources = {}
    for name in _export_names(config):
        content = files[name]
        members = _export_members(name, content)
        bounded_members = []
        member_lineage = []
        for filename, original in members:
            fields, rows = _export_rows(filename, original, per_symbol=len(members) == 2)
            destination = StringIO(newline="")
            writer = csv.DictWriter(destination, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            original_row_numbers = []
            for row_number, session, symbol, row in rows:
                if STARTS[symbol] <= session <= LAST_MARK:
                    writer.writerow(row)
                    original_row_numbers.append(row_number)
            if not original_row_numbers:
                raise ValueError(f"No development sessions in export member: {filename}")
            bounded = destination.getvalue().encode("utf-8")
            bounded_members.append((filename, bounded))
            member_lineage.append({
                "name": filename, "original_sha256": digest(original), "selected_sha256": digest(bounded),
                "original_row_numbers": original_row_numbers,
            })
        if Path(name).suffix.lower() == ".zip":
            output = BytesIO()
            with ZipFile(output, "w") as archive:
                for filename, payload in bounded_members:
                    archive.writestr(ZipInfo(filename), payload)
            selected_files[name] = output.getvalue()
        else:
            selected_files[name] = bounded_members[0][1]
        sources[name] = {
            "original_sha256": digest(content), "selected_sha256": digest(selected_files[name]),
            "members": member_lineage,
        }
    return selected_files, {
        "source_kind": "owner_full_history_export",
        "start_by_symbol": STARTS, "end_session": LAST_MARK, "files": sources,
    }


def import_development(
    files: dict[str, bytes], received: datetime,
) -> tuple[ValidatedDataset, tuple[DecisionSession, ...], dict]:
    return import_window(files, received, STARTS, LAST_MARK, FIRST_SIGNAL, development=True)


SPLIT = date(2017, 11, 30)


def import_window(files, received, starts, last, first_signal, *, development=False):
    config = tomllib.loads(files["bundle.toml"].decode("utf-8"))
    _check_settings(config)
    retrieved = _retrieval_time(config, received)
    names = _export_names(config)
    if set(files) != {"bundle.toml", *names}:
        raise ValueError("Inputs must contain only bundle.toml and its two named exports")

    calendar = xnys(min(starts.values()), last)
    closes = {
        session.date(): calendar.session_close(session).to_pydatetime()
        for session in calendar.sessions_in_range(min(starts.values()), last)
    }
    raw, raw_members = _parse_group(names[0], files[names[0]], closes, starts, last, development)
    adjusted, adjusted_members = _parse_group(names[1], files[names[1]], closes, starts, last, development)
    if raw.keys() != adjusted.keys():
        raise ValueError("Unadjusted and adjusted exports have different symbol/session keys")

    bars = []
    for session, symbol in sorted(raw):
        raw_values, raw_ref = raw[session, symbol]
        adj_values, adj_ref = adjusted[session, symbol]
        if not development:
            multiplier = 2 if symbol == "BIL" and session < SPLIT else 1
            if raw_values[4] != multiplier * adj_values[4]:
                raise ValueError(f"Unexpected raw/adjusted share units for {symbol} on {session}")
        bar = SessionBar(
            symbol, session, closes[session], *raw_values, adj_values[3], raw_ref, adj_ref, retrieved, received,
        )
        validate_bar(bar, fractional=not development and session >= date(2026, 2, 23))
        if min(retrieved, received) < bar.close_utc:
            raise ValueError(f"Export retrieval or import receipt predates {symbol} close on {session}")
        if session >= starts[symbol]:
            bars.append(bar)
    bars = tuple(bars)
    validate_coverage(bars, calendar, starts, last)
    for symbol, minimum in (("SPY", 220), ("BIL", 20)):
        if sum(row.symbol == symbol and row.session <= first_signal for row in bars) < minimum:
            raise ValueError(f"Insufficient {symbol} warm-up")
    if min(starts.values()) < SPLIT <= last and not any(
        item["symbol"] == "BIL" and item["session"] == SPLIT and item["kind"] == "split"
        and Decimal(item["value"]) == Decimal("0.5") for item in config["actions"]
    ):
        raise ValueError("Missing BIL reverse split evidence")
    action_checks = validate_actions(bars, config.get("actions", []))
    with localcontext(prec=40):
        scales = {
            bar.symbol: bar.raw_close / bar.adjusted_close for bar in bars if bar.session == last
        }
    # A common finite Decimal multiplier keeps ordinary price ties intact.
    rebased = []
    with localcontext() as context:
        for bar in bars:
            scale = scales[bar.symbol]
            context.prec = len(bar.adjusted_close.as_tuple().digits) + len(scale.as_tuple().digits)
            rebased.append(replace(bar, adjusted_close=bar.adjusted_close * scale))
    rebased = tuple(rebased)
    source_hashes = tuple(digest(files[name]) for name in names)
    details = {
        "settings": EXPORT_SETTINGS, "source_url": config["source_url"], "terms_reference": config["terms_reference"],
        "calendar": calendar.name, "calendar_version": version("exchange-calendars"),
        "schema_version": SCHEMA_VERSION, "parser_version": 3 if development else 4, "actions": config["actions"],
        "start_by_symbol": starts, "end_session": last, "source_sha256": source_hashes,
        "members": [raw_members, adjusted_members], "data_kind": DataKind.MARKET,
    }
    normalized = [
        {key: value for key, value in asdict(bar).items() if key not in {"retrieved_at_utc", "first_seen_at_utc"}}
        for bar in rebased
    ]
    details["normalized_sha256"] = digest(json_bytes(normalized))
    manifest = SnapshotManifest(
        digest(json_bytes(details)), SCHEMA_VERSION, DataKind.MARKET, EXPORT_SETTINGS["provider"],
        details["calendar"], details["calendar_version"], source_hashes, details["normalized_sha256"],
    )
    receipt = dict(
        details, retrieved_at_utc=retrieved, first_seen_at_utc=received,
        retrieval_time_basis="owner_reported" if "retrieved_at_utc" in config else "import_receipt_upper_bound",
        availability_basis="modeled_historical_cutoff", action_checks=action_checks,
    )
    if first_signal == last:
        receipt["availability_basis"] = "observed_paper_receipt"
        schedule = ()
    else:
        schedule = weekly_schedule(calendar, first_signal, last)
    return ValidatedDataset(manifest, rebased), schedule, receipt


def _check_settings(config: dict) -> None:
    if config.get("settings") != EXPORT_SETTINGS:
        raise ValueError("Confirm the registered daily regular-session export settings, adjustments and as-traded units")
    source = urlsplit(config["source_url"])
    if source.scheme != "https" or source.query or source.fragment or source.username or source.password:
        raise ValueError("Use an HTTPS source URL without access credentials or query parameters")
    if source.hostname not in {"marilux.dev", "www.marilux.dev"}:
        raise ValueError("Expected a Marilux export source")
    if not isinstance(config.get("terms_reference"), str) or not config["terms_reference"].strip():
        raise ValueError("Supply a dated terms reference")


def _retrieval_time(config: dict, received: datetime) -> datetime:
    retrieved = config.get("retrieved_at_utc", received)
    if not isinstance(retrieved, datetime) or retrieved.utcoffset() != timedelta(0) or retrieved > received:
        raise ValueError("retrieved_at_utc must be an aware UTC timestamp no later than import receipt")
    return retrieved.astimezone(UTC)


def _export_members(name: str, content: bytes) -> list[tuple[str, bytes]]:
    if Path(name).suffix.lower() == ".zip":
        with ZipFile(BytesIO(content)) as archive:
            entries = [entry for entry in archive.infolist() if not entry.is_dir()]
            if (
                len(entries) != 2 or len({entry.filename for entry in entries}) != 2
                or any(PurePosixPath(entry.filename).suffix.lower() != ".csv" for entry in entries)
            ):
                raise ValueError("An export ZIP must contain two distinct CSV members")
            return [(entry.filename, archive.read(entry)) for entry in entries]
    return [(name, content)]


def _export_rows(filename: str, original: bytes, *, per_symbol: bool, symbols=STARTS):
    reader = csv.DictReader(StringIO(original.decode("utf-8-sig"), newline=""), strict=True)
    fields = reader.fieldnames or []
    dates = [field for field in ("date", "datetime_et", "time") if field in fields]
    tickers = [field for field in ("symbol", "ticker") if field in fields]
    if (
        len(set(fields)) != len(fields) or len(dates) != 1 or len(tickers) > 1
        or not set(PRICE_FIELDS).issubset(fields)
    ):
        raise ValueError("Expected one date, datetime_et or time column and open, high, low, close, volume")
    filename_symbol = PurePosixPath(filename).stem.split("_")[0]

    def rows():
        for count, row in enumerate(reader, 1):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Invalid CSV width in {filename} at data row {count}")
            symbol = row[tickers[0]] if tickers else filename_symbol
            if symbol not in symbols or (not per_symbol and not tickers):
                raise ValueError("Expected supported symbols in the CSV or in per-symbol ZIP member names")
            if per_symbol and filename_symbol in symbols and filename_symbol != symbol:
                raise ValueError(f"Ticker column disagrees with the ZIP member name: {filename}")
            yield count, _session_date(row[dates[0]]), symbol, row

    return fields, rows()


def _parse_group(
    name: str, content: bytes, closes: dict[date, datetime], starts, last, development,
) -> tuple[dict, list[dict]]:
    members = _export_members(name, content)
    bars = {}
    member_receipts = []
    for filename, original in members:
        source_hash = digest(original)
        _, rows = _export_rows(filename, original, per_symbol=len(members) == 2)
        count = 0
        member_symbols = set()
        for count, session, symbol, row in rows:
            member_symbols.add(symbol)
            start = BIL_INCEPTION if development and symbol == "BIL" else starts[symbol]
            if session < start or session > last:
                raise ValueError(f"Export row outside registered span: {symbol} {session}")
            if session not in closes:
                raise ValueError(f"Not a regular XNYS session: {symbol} {session}")
            key = session, symbol
            if key in bars:
                raise ValueError(f"Duplicate export session: {symbol} {session}")
            values = tuple(Decimal(row[field]) for field in PRICE_FIELDS)
            if any(not value.is_finite() or value <= 0 for value in values):
                raise ValueError(f"Expected finite positive export fields for {symbol} on {session}")
            if not values[2] <= min(values[0], values[3]) <= max(values[0], values[3]) <= values[1]:
                raise ValueError(f"Inconsistent export OHLC for {symbol} on {session}")
            bars[key] = (values, SourceRow(source_hash, count))
        if not count:
            raise ValueError(f"Empty daily export member: {filename}")
        if len(members) == 2 and len(member_symbols) != 1:
            raise ValueError(f"Expected one ticker per ZIP member: {filename}")
        member_receipts.append({
            "name": filename, "sha256": source_hash, "row_count": count, "symbols": sorted(member_symbols),
        })
    return bars, member_receipts


def _session_date(value: str) -> date:
    if len(value) == 10:
        return date.fromisoformat(value)
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is not None:
        timestamp = timestamp.astimezone(NEW_YORK)
    if timestamp.time() != datetime.min.time():
        raise ValueError("Daily timestamps must be New York midnight")
    return timestamp.date()
