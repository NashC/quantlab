"""Offline adapters for historical qualification. Preserve the inputs exactly as received."""

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from decimal import Context, Decimal, localcontext
from io import BytesIO
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest
from quantlab.history_coverage import ARCHIVE_STARTS, STARTS, archive_symbols
from quantlab.ingest import PRICE_FIELDS, _check_settings, _export_names, _export_rows, _retrieval_time

_LIMIT = 32 * 1024 * 1024
ISSUER_FILES = ("distributions.xlsx", "receipts.json", "split.pdf")
BIL_SPLIT = "2017-11-30"


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


def _json(data):
    return json.loads(data, parse_float=Decimal, object_pairs_hook=_unique)


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > _LIMIT:
        raise ValueError(f"Expected a regular local file up to 32 MiB for {path.name}")
    return path.read_bytes()


def _responses(receipt):
    if not isinstance(receipt, dict) or not isinstance(receipt.get("files"), dict):
        raise ValueError("Expected a receipt with a files mapping")
    symbols = set()
    for name, meta in receipt["files"].items():
        symbol, _, endpoint = name.partition("-")
        if (symbol not in ARCHIVE_STARTS or endpoint not in ("eod.json", "div.json", "splits.json")
                or not isinstance(meta, dict)):
            raise ValueError("Unexpected response in EODHD receipt")
        symbols.add(symbol)
    if symbols:
        archive_symbols(symbols)
    return receipt["files"]


def read_sources(provider, folder, issuer=None):
    if provider == "Marilux":
        data = _read(folder / "bundle.toml")
        files = {"bundle.toml": data}
        config = tomllib.loads(data.decode())
        if {"acquisition_sha256", "raw_retrieved_at_utc", "adjusted_retrieved_at_utc"} & config.keys():
            files["acquisition.json"] = _read(folder.resolve().parent / "acquisition.json")
        for name in _export_names(config):
            files[name] = _read(folder / name)
        if issuer:
            files.update({name: _read(issuer / name) for name in ISSUER_FILES})
    elif provider == "EODHD" and issuer is None:
        data = _read(folder / "receipt.json")
        files = {"receipt.json": data}
        for name in _responses(_json(data)):
            files[name] = _read(folder / name)
    else:
        raise ValueError("Use issuer evidence only with Marilux")
    return files


def _members(name, data):
    if name.lower().endswith(".csv"):
        return [(name, data)]
    with ZipFile(BytesIO(data)) as z:
        entries = z.infolist()
        if (not 1 <= len(entries) <= len(STARTS) or len(set(z.namelist())) != len(entries)
                or sum(e.file_size for e in entries) > _LIMIT
                or any(Path(e.filename).name != e.filename or not e.filename.lower().endswith(".csv")
                       or e.flag_bits & 1 or e.compress_type not in (0, 8) for e in entries)):
            raise ValueError("Expected a bounded ZIP of distinct, unencrypted ticker CSVs")
        return [(e.filename, z.read(e)) for e in entries]


def member_hashes(files):
    """Extracted provider CSVs remain provider data even when renamed."""
    return {digest(member) for name, data in files if name.lower().endswith(".zip")
            for _, member in _members(name, data)}


def _group(name, data, mode):
    rows, invalid = inspect_group(name, data, mode)
    if invalid:
        symbol, day = invalid[0]
        raise ValueError(f"Invalid {mode} OHLC or volume for {symbol} on {day}")
    return rows


def _label(name, mode):
    """Parse explicit daily labels. Generic grouped CSVs have no filename contract."""
    if not re.match(r"^[A-Za-z_]+_day_", name):
        return None
    match = re.fullmatch(r"([A-Za-z_]+)_day_(raw|adj)_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)\.(zip|csv)", name)
    if not match:
        year = re.fullmatch(r"([A-Z]{3})_day_(raw|adj)_(\d{4})\.csv", name)
        if not year or year[1] not in STARTS or year[2] != mode:
            raise ValueError(f"Unexpected daily export label on {name}")
        return {year[1]}, False, date(int(year[3]), 1, 1), date(int(year[3]), 12, 31)
    if match[2] != mode:
        raise ValueError(f"Unexpected adjustment label on {name}")
    first, last = map(date.fromisoformat, match.group(3, 4))
    if first > last:
        raise ValueError(f"Reversed dates on {name}")
    names = match[1].split("_")
    extra = names[-1] == "etc"
    if extra:
        names.pop()
    if not names or len(set(names)) != len(names) or set(names) - STARTS.keys():
        raise ValueError(f"Unknown or repeated ETF in {name}")
    return set(names), extra, first, last


def _match_label(label, symbols, first, last):
    if label is None:
        return
    advertised, extra, start, end = label
    if not advertised.issubset(symbols) or extra != bool(symbols - advertised):
        raise ValueError("Daily export ticker label disagrees with the contents")
    if not start <= first <= last <= end:
        raise ValueError("Bar outside daily export label dates")


def inspect_group(name, data, mode):
    """Preserve defective row dates for staging. Strict imports reject the whole group."""
    invalid = []
    result = {}
    tickers = set()
    outer = _label(name, mode)
    for member, original in _members(name, data):
        label = _label(member, mode)
        if outer and label and (label[2] < outer[2] or label[3] != outer[3]):
            raise ValueError("Inconsistent ZIP and CSV label dates")
        per_symbol = name.lower().endswith(".zip")
        _, rows = _export_rows(member, original, per_symbol=per_symbol, symbols=STARTS)
        seen = set()
        first, last = date.max, date.min
        for _, day, symbol, row in rows:
            first, last = min(first, day), max(last, day)
            key = symbol, day.isoformat()
            if key in result:
                raise ValueError(f"Duplicate {symbol} bar on {day}")
            if symbol in tickers:
                raise ValueError(f"Multiple members for {symbol}")
            if any(len(row[k]) > 38 or not re.fullmatch(r"[0-9]*\.?[0-9]+", row[k]) for k in PRICE_FIELDS):
                raise ValueError(f"Invalid {mode} price or volume for {symbol} on {day}")
            op, high, low, close, volume = (Decimal(row[k]) for k in PRICE_FIELDS)
            if not 0 < low <= min(op, close) <= max(op, close) <= high or volume <= 0:
                invalid.append(key)
            seen.add(symbol)
            result[key] = {k: row[k] for k in PRICE_FIELDS}
        if not seen or (per_symbol and len(seen) != 1):
            raise ValueError("Expected nonempty history and one ticker per ZIP member")
        _match_label(label, seen, first, last)
        tickers.update(seen)
    if outer:
        dates = [day for _, day in result]
        _match_label(outer, tickers, date.fromisoformat(min(dates)), date.fromisoformat(max(dates)))
    return result, invalid


def _issuer_cash(files):
    """State Street export with a receipt and the owner-reviewed BIL Form 8937."""
    hashes = _json(files["receipts.json"])["source_sha256"]
    for name in ("distributions.xlsx", "split.pdf"):
        if digest(files[name]) != hashes[name]:
            raise ValueError("Issuer evidence hash mismatch")
    return state_street_cash(files["distributions.xlsx"])


def state_street_cash(data, *, symbols=("SPY", "BIL"), payment_dates=None, components=None, cusips=None):
    """Parse the first sheet of the State Street US ETF distribution workbook."""
    with ZipFile(BytesIO(data)) as workbook:
        def xml(name):
            if workbook.getinfo(name).file_size > _LIMIT or workbook.namelist().count(name) != 1:
                raise ValueError("Unexpected issuer worksheet")
            return ET.fromstring(workbook.read(name))
        try:
            strings = ["".join(item.itertext()) for item in xml("xl/sharedStrings.xml")]
            rows = xml("xl/worksheets/sheet1.xml").find("{*}sheetData")
        except ET.ParseError as exc:
            raise ValueError("Malformed issuer XML") from exc
    expected = ["FUND NAME", "TICKER", "CUSIP", "EX-DATE", "RECORD DATE", "PAYABLE DATE",
                "DIVIDEND ($)", "SHORT TERM CAPITAL GAIN ($)", "LONG TERM CAPITAL GAIN ($)", "FREQUENCY"]
    result = {symbol: {} for symbol in symbols}
    if rows is None or not len(rows):
        raise ValueError("Missing issuer records")
    for i, row in enumerate(rows):
        cells = {}
        for c in row:
            col = re.sub(r"[0-9]+$", "", c.get("r", ""))
            if col in cells:
                raise ValueError("Duplicate issuer column")
            if ((cusips is not None and col in ("B", "C", "D")
                 or payment_dates is not None and col in ("B", "D", "F")
                 or components is not None and col in ("B", "D", "G", "H", "I")) and c.find("{*}f") is not None):
                raise ValueError("Expected original State Street payment fields without formulas")
            value = c.findtext("{*}v")
            if c.get("t") == "s":
                if not 0 <= int(value) < len(strings):
                    raise ValueError("Invalid issuer shared string")
                value = strings[int(value)]
            cells[col] = value
        if i == 0:
            if [cells.get(k) for k in "ABCDEFGHIJ"] != expected:
                raise ValueError("Unknown distribution columns")
            continue
        symbol = cells.get("B")
        if symbol in result:
            day = datetime.strptime(cells["D"], "%m/%d/%Y").date().isoformat()
            values = [Decimal(cells["G"]), Decimal(cells.get("H") or 0), Decimal(cells.get("I") or 0)]
            if day in result[symbol] or any(
                not n.is_finite() or n < 0 or abs(n.as_tuple().exponent) > 16 or n > 10000 for n in values
            ):
                raise ValueError("Invalid issuer distribution")
            result[symbol][day] = sum(values)
            if cusips is not None:
                cusips.setdefault(symbol, {})[day] = cells.get("C")
            if components is not None:
                components.setdefault(symbol, {})[day] = dict(zip(("dividend", "short_term", "long_term"), values))
            if payment_dates is not None:
                # Keep the workbook text, including missing or suspect payment dates.
                payment_dates.setdefault(symbol, {})[day] = cells.get("F")
    return result


def _marilux(files, received):
    config = tomllib.loads(files["bundle.toml"].decode())
    _check_settings(config)
    retrieved = _retrieval_time(config, received)
    raw_name, adj_name = _export_names(config)
    expected = {"bundle.toml", raw_name, adj_name}
    if "acquisition.json" in files:
        expected.add("acquisition.json")
    if "distributions.xlsx" in files:
        expected.update(ISSUER_FILES)
    if set(files) != expected:
        raise ValueError("Unexpected Marilux source set")
    raw = _group(raw_name, files[raw_name], "raw")
    adjusted = _group(adj_name, files[adj_name], "adj")
    if raw.keys() != adjusted.keys():
        raise ValueError("Raw and adjusted sessions differ")
    cash = _issuer_cash(files) if "distributions.xlsx" in files else {}
    series = {}
    for (symbol, day), bar in sorted(raw.items()):
        panel = series.setdefault(symbol, dict(bars=[], dividends=[], splits=[], actions="missing"))
        adj = adjusted[symbol, day]
        panel["bars"].append(dict(date=day, **bar, adjusted_close=adj["close"]))
        if symbol in cash:
            multiplier = 2 if symbol == "BIL" and day < BIL_SPLIT else 1
            if Decimal(bar["volume"]) != multiplier * Decimal(adj["volume"]):
                raise ValueError(f"Unexpected {symbol} share units on {day}")
    evidence = {}
    for symbol in series.keys() & cash.keys():
        panel = series[symbol]
        first, last = panel["bars"][0]["date"], panel["bars"][-1]["date"]
        if symbol == "BIL" and first <= BIL_SPLIT <= last:
            panel["splits"].append(dict(date=BIL_SPLIT, ratio="0.5"))
        panel["dividends"] = [dict(date=day, amount=format(amount, "f"))
                              for day, amount in sorted(cash[symbol].items()) if first <= day <= last and amount]
        days = (date.fromisoformat(last) - date.fromisoformat(first)).days
        if not cash[symbol] or (not panel["dividends"] and days >= 365):
            raise ValueError("Missing issuer distribution history")
        panel["actions"] = "State Street workbook and reviewed BIL split schedule"
        # Include zero-dollar issuer rows in the cadence check, never in cash returns.
        dates = sorted(day for day in cash[symbol] if first <= day <= last)
        limit = 120 if symbol == "SPY" else 55
        gaps = []
        for left, right in pairwise([first, *dates, last]):
            days = (date.fromisoformat(right) - date.fromisoformat(left)).days
            if days > limit:
                gaps.append(dict(start=left, end=right, days=days))
        evidence[symbol] = dict(issuer_rows=len(dates), gap_limit_days=limit, gaps=gaps)
    basis = "owner_reported" if "retrieved_at_utc" in config else "import_upper_bound"
    return series, retrieved, "as_traded_shares", basis, evidence


def _number(value):
    number = Decimal(str(value))
    if (not number.is_finite() or number <= 0 or abs(number.as_tuple().exponent) > 30
            or len(number.as_tuple().digits) > 38):
        raise ValueError("Invalid EODHD value")
    return format(number, "f")


def _eodhd(files, received):
    receipt = _json(files["receipt.json"])
    if (not isinstance(receipt, dict) or receipt.get("source") != "EODHD"
            or receipt.get("status") not in ("review", "collected")):
        raise ValueError("Expected a completed EODHD receipt")
    sources = _responses(receipt)
    if any(name.partition("-")[0] + "-eod.json" not in sources for name in sources):
        raise ValueError("Action response has no price history")
    if set(files) != {"receipt.json", *sources}:
        raise ValueError("Unexpected EODHD source set")
    flags = receipt.get("flags", [])
    if not isinstance(flags, list) or not all(isinstance(f, str) and f in sources for f in flags):
        raise ValueError("Unknown EODHD review flag")
    completed = datetime.fromisoformat(receipt["completed"]) if "completed" in receipt else received
    if completed.utcoffset() != timedelta(0) or completed > received:
        raise ValueError("Invalid receipt completion time")
    series = {}
    zero_volume = {}
    latest = None
    for name, meta in sources.items():
        symbol, kind = name.removesuffix(".json").split("-")
        if digest(files[name]) != meta["sha256"]:
            raise ValueError("Unexpected EODHD symbol or response digest")
        when = datetime.fromisoformat(meta["received"])
        if when.utcoffset() != timedelta(0) or when > completed:
            raise ValueError("Invalid response time")
        latest = max(latest or when, when)
        first, last = (date.fromisoformat(meta[k]) for k in ("first", "through"))
        if (first > last or first.isoformat() != meta["first"] or last.isoformat() != meta["through"]
                or last > when.astimezone(NEW_YORK).date() or first.year < 1990):
            raise ValueError("Invalid endpoint range")
        calendar = xnys(first, last)
        if calendar.is_session(last) and calendar.session_close(last) > when:
            raise ValueError("EODHD response predates requested close")
        rows = _json(files[name])
        if (not isinstance(rows, list) or type(meta["rows"]) is not int or len(rows) != meta["rows"]
                or not all(isinstance(row, dict) and isinstance(row.get("date"), str) for row in rows)):
            raise ValueError("Unexpected EODHD response count")
        panel = series.setdefault(symbol, dict(bars=[], dividends=[], splits=[], actions="missing"))
        seen = set()
        for row in sorted(rows, key=lambda item: item["date"]):
            day = row["date"]
            if row.get("symbol", symbol) not in (symbol, symbol + ".US"):
                raise ValueError("Response symbol disagrees with its filename")
            if not first <= date.fromisoformat(day) <= last:
                raise ValueError("Response outside receipt window")
            if kind == "eod":
                if symbol not in STARTS:
                    if day in seen or date.fromisoformat(day).isoformat() != day:
                        raise ValueError("Duplicate or noncanonical EODHD session")
                    seen.add(day)
                    if type(row["volume"]) in (int, Decimal) and row["volume"] == 0:
                        # A flat, zero-volume quote is preserved in the receipt only.
                        # Never allow returns to bridge it or hide a second price row.
                        prices = {Decimal(_number(row[k])) for k in ("open", "high", "low", "close")}
                        _number(row["adjusted_close"])
                        if len(prices) != 1 or not calendar.is_session(date.fromisoformat(day)):
                            raise ValueError("Invalid zero-volume EODHD quote")
                        zero_volume.setdefault(symbol, []).append(day)
                        continue
                volume = Decimal(_number(row["volume"]))
                if volume != volume.to_integral_value():
                    raise ValueError("Expected whole EODHD share volume")
                panel["bars"].append(dict(date=day, **{k: _number(row[k]) for k in (*PRICE_FIELDS, "adjusted_close")}))
            elif kind == "div":
                if row["currency"] != "USD":
                    raise ValueError("Expected USD")
                panel["dividends"].append(dict(date=day, amount=_number(row["unadjustedValue"])))
            elif kind == "splits":
                if not isinstance(row["split"], str):
                    raise ValueError("Expected new/old share terms")
                a, b = row["split"].split("/")
                with localcontext(prec=30):
                    ratio = Decimal(_number(a)) / Decimal(_number(b))
                panel["splits"].append(dict(date=day, ratio=format(ratio, "f")))
    for symbol, panel in series.items():
        bars = sources[f"{symbol}-eod.json"]
        actions = [sources.get(f"{symbol}-{kind}.json") for kind in ("div", "splits")]
        if all(m and m["first"] <= bars["first"] and m["through"] >= bars["through"] for m in actions):
            panel["actions"] = "EODHD reported"
    evidence = {}
    for symbol in series:
        flagged = []
        for name, meta in sources.items():
            if not name.startswith(symbol + "-"):
                continue
            revision = meta.get("revision", {})
            if not isinstance(revision, dict):
                raise ValueError("Invalid EODHD revision record")
            if name in flags or revision.get("review"):
                flagged.append(name)
        evidence[symbol] = dict(flagged_responses=sorted(flagged),
                                receipt_review=receipt["status"] == "review" and not flags)
        if symbol in zero_volume:
            evidence[symbol]["excluded_zero_volume"] = zero_volume[symbol]
    return series, latest, "provider_post_split_shares", "last_response", evidence


def normalize(provider, files, received):
    with localcontext(Context(prec=80)):
        if provider == "Marilux":
            return _marilux(files, received)
        if provider == "EODHD":
            return _eodhd(files, received)
    raise ValueError("Unknown historical provider")
