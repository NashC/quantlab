"""Offline adapters for historical qualification. Preserve the inputs exactly as received."""

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest
from quantlab.history_coverage import STARTS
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


def read_sources(provider, folder, issuer=None):
    if provider == "Marilux":
        data = _read(folder / "bundle.toml")
        files = {"bundle.toml": data}
        for name in _export_names(tomllib.loads(data.decode())):
            files[name] = _read(folder / name)
        if issuer:
            files.update({name: _read(issuer / name) for name in ISSUER_FILES})
    elif provider == "EODHD" and issuer is None:
        data = _read(folder / "receipt.json")
        files = {"receipt.json": data}
        for name in _json(data)["files"]:
            if not re.fullmatch(r"[A-Z]{3}-(eod|div|splits)\.json", name) or name[:3] not in STARTS:
                raise ValueError("Unexpected response name in EODHD receipt")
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


def _group(name, data):
    result = {}
    for member, original in _members(name, data):
        per_symbol = name.lower().endswith(".zip")
        _, rows = _export_rows(member, original, per_symbol=per_symbol, symbols=STARTS)
        seen = set()
        for _, day, symbol, row in rows:
            key = symbol, day.isoformat()
            if key in result:
                raise ValueError(f"Duplicate {symbol} bar on {day}")
            seen.add(symbol)
            result[key] = {k: row[k] for k in PRICE_FIELDS}
        if not seen or (per_symbol and len(seen) != 1):
            raise ValueError("Expected nonempty history and one ticker per ZIP member")
    return result


def _issuer_cash(files):
    """State Street export with a receipt and the owner-reviewed BIL Form 8937."""
    hashes = _json(files["receipts.json"])["source_sha256"]
    for name in ("distributions.xlsx", "split.pdf"):
        if digest(files[name]) != hashes[name]:
            raise ValueError("Issuer evidence hash mismatch")
    with ZipFile(BytesIO(files["distributions.xlsx"])) as workbook:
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
    result = {"SPY": {}, "BIL": {}}
    if rows is None or not len(rows):
        raise ValueError("Missing issuer records")
    for i, row in enumerate(rows):
        cells = {}
        for c in row:
            col = re.sub(r"[0-9]+$", "", c.get("r", ""))
            if col in cells:
                raise ValueError("Duplicate issuer column")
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
    return result


def _marilux(files, received):
    config = tomllib.loads(files["bundle.toml"].decode())
    _check_settings(config)
    retrieved = _retrieval_time(config, received)
    raw_name, adj_name = _export_names(config)
    raw, adjusted = (_group(name, files[name]) for name in (raw_name, adj_name))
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
    return series, retrieved, "as_traded_shares"


def _number(value):
    number = Decimal(str(value))
    if not number.is_finite() or number <= 0 or abs(number.as_tuple().exponent) > 30:
        raise ValueError("Invalid EODHD value")
    return format(number, "f")


def _eodhd(files, received):
    receipt = _json(files["receipt.json"])
    if (not isinstance(receipt, dict) or receipt.get("source") != "EODHD"
            or receipt.get("status") not in ("review", "collected")):
        raise ValueError("Expected a completed EODHD receipt")
    sources = receipt["files"]
    series = {}
    latest = None
    for name, meta in sources.items():
        symbol, kind = name.removesuffix(".json").split("-")
        if symbol not in STARTS or digest(files[name]) != meta["sha256"]:
            raise ValueError("Unexpected EODHD symbol or response digest")
        when = datetime.fromisoformat(meta["received"])
        if when.utcoffset() != timedelta(0) or when > received:
            raise ValueError("Invalid response time")
        latest = max(latest or when, when)
        first, last = (date.fromisoformat(meta[k]) for k in ("first", "through"))
        if (first > last or first.isoformat() != meta["first"] or last.isoformat() != meta["through"]
                or last > when.astimezone(NEW_YORK).date() or first.year < 1990):
            raise ValueError("Invalid endpoint range")
        if kind == "eod":
            calendar = xnys(first, last)
            if calendar.is_session(last) and calendar.session_close(last) > when:
                raise ValueError("EODHD price response predates requested close")
        rows = _json(files[name])
        if (not isinstance(rows, list) or type(meta["rows"]) is not int or len(rows) != meta["rows"]
                or not all(isinstance(row, dict) and isinstance(row.get("date"), str) for row in rows)):
            raise ValueError("Unexpected EODHD response count")
        panel = series.setdefault(symbol, dict(bars=[], dividends=[], splits=[], actions="missing"))
        for row in sorted(rows, key=lambda item: item["date"]):
            day = row["date"]
            if not first <= date.fromisoformat(day) <= last:
                raise ValueError("Response outside receipt window")
            if kind == "eod":
                if Decimal(_number(row["volume"])) % 1:
                    raise ValueError("Expected whole EODHD share volume")
                panel["bars"].append(dict(date=day, **{k: _number(row[k]) for k in (*PRICE_FIELDS, "adjusted_close")}))
            elif kind == "div":
                if row["currency"] != "USD":
                    raise ValueError("Expected USD")
                panel["dividends"].append(dict(date=day, amount=_number(row["unadjustedValue"])))
            elif kind == "splits":
                a, b = row["split"].split("/")
                with localcontext(prec=30):
                    ratio = Decimal(_number(a)) / Decimal(_number(b))
                panel["splits"].append(dict(date=day, ratio=format(ratio, "f")))
    for symbol, panel in series.items():
        bars = sources[f"{symbol}-eod.json"]
        actions = [sources.get(f"{symbol}-{kind}.json") for kind in ("div", "splits")]
        if all(m and m["first"] <= bars["first"] and m["through"] >= bars["through"] for m in actions):
            panel["actions"] = "EODHD reported"
    return series, latest, "provider_post_split_shares"


def normalize(provider, files, received):
    if provider == "Marilux":
        return _marilux(files, received)
    if provider == "EODHD":
        return _eodhd(files, received)
    raise ValueError("Unknown historical provider")
