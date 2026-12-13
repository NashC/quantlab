"""Reconcile reviewed ex-date cash against supported issuer workbook formats."""

import re
import xml.etree.ElementTree as ET
from datetime import date
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from quantlab.calendar import xnys
from quantlab.codec import digest
from quantlab.history_sources import _read, state_street_cash

_NAMES = {
    "IWM": "iShares Russell 2000 ETF",
    "EEM": "iShares MSCI Emerging Markets ETF",
    "EFA": "iShares MSCI EAFE ETF",
    "IEF": "iShares 7-10 Year Treasury Bond ETF",
    "TLT": "iShares 20+ Year Treasury Bond ETF",
}
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_DISTRIBUTIONS = ["Record Date", "Ex-Date", "Payable Date", "Total Distribution",
                  "Income", "ST Cap Gains", "LT Cap Gains", "Return of Capital"]


def _sheet(text, name):
    # Some workbooks contain unescaped ampersands in unrelated disclaimer URLs.
    # Read only the named SpreadsheetML table. Never rewrite the original bytes.
    marker = f'<ss:Worksheet ss:Name="{name}">'
    if text.count(marker) != 1:
        raise ValueError(f"Expected a single {name} worksheet")
    section, end, _ = text.partition(marker)[2].partition("</ss:Worksheet>")
    if not end or "<!" in section or "<ss:Worksheet" in section:
        raise ValueError(f"Unexpected {name} worksheet contents")
    try:
        tables = ET.fromstring('<root xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">' +
                               section + "</root>").findall("{*}Table")
    except ET.ParseError as exc:
        raise ValueError(f"Malformed {name} worksheet") from exc
    if len(tables) != 1:
        raise ValueError(f"Expected a single {name} table")
    for row in tables[0].findall("{*}Row"):
        cells = row.findall("{*}Cell")
        if any(len(c.findall("{*}Data")) != 1 or any(k.endswith("}Index") for k in c.attrib) for c in cells):
            raise ValueError(f"Unexpected {name} cell layout")
        yield [c.findtext("{*}Data") for c in cells]


def _values(rows, date_col, cash_col, meta, width):
    values = {}
    for row in rows:
        if len(row) != width:
            raise ValueError("Unexpected issuer worksheet width")
        raw = row[date_col]
        if not re.fullmatch(r"[A-Z][a-z]{2} \d\d, \d{4}", raw):
            raise ValueError("Invalid issuer worksheet date")
        day = date(int(raw[8:]), _MONTHS.index(raw[:3]) + 1, int(raw[4:6])).isoformat()
        if not meta["first"] <= day <= meta["through"]:
            continue
        text = row[cash_col]
        if text == "--" and cash_col == 2:
            text = "0"
        if day in values or not re.fullmatch(r"\d{1,12}(?:\.\d{1,18})?", text):
            raise ValueError("Duplicate date or invalid issuer cash")
        values[day] = Fraction(text)
    return values


def _ishares(data, symbol, meta, splits):
    text = data.decode("utf-8-sig")
    holdings = _sheet(text, "Holdings")
    next(holdings, None)
    if next(holdings, None) != [_NAMES[symbol]]:
        raise ValueError(f"Wrong iShares workbook for {symbol}")
    history, payouts = _sheet(text, "Historical"), _sheet(text, "Distributions")
    fields = next(history, [])
    if fields[:3] != ["As Of", "NAV per Share", "Ex-Dividends"] or next(payouts, []) != _DISTRIBUTIONS:
        raise ValueError("Unknown iShares distribution columns")
    daily = _values(history, 0, 2, meta, len(fields))
    distributions = _values(payouts, 1, 3, meta, len(_DISTRIBUTIONS))
    start, end = (date.fromisoformat(meta[k]) for k in ("first", "through"))
    sessions = xnys(start, end).sessions_in_range(start, end)
    if any(s.date().isoformat() not in daily for s in sessions):
        raise ValueError(f"Incomplete iShares daily evidence for {symbol}")
    if {d: v for d, v in daily.items() if v} != {d: v for d, v in distributions.items() if v}:
        raise ValueError(f"iShares worksheets disagree for {symbol}")
    # The reviewed iShares format uses split-adjusted amounts. Restore the
    # historical share basis using independently recorded subsequent splits.
    for event in splits:
        for day in distributions:
            if day < event["date"]:
                distributions[day] *= Fraction(event["ratio"])
    return distributions


def check_workbooks(folder: Path, funds: dict) -> None:
    """Check exact dates and amounts for recognized issuer files after validating metadata."""
    state_street = {}
    for symbol, entries in funds.items():
        meta = entries.get("dividends")
        if not meta:
            continue
        path = folder / meta["file"]
        ishares = symbol in _NAMES and path.suffix.lower() == ".xls"
        ssga = symbol in ("SPY", "BIL") and path.suffix.lower() == ".xlsx"
        if not (ishares or ssga):
            continue
        data = _read(path)
        if digest(data) != meta["sha256"]:
            raise ValueError("Issuer workbook changed during verification")
        if ishares:
            records = _ishares(data, symbol, meta, entries.get("splits", {}).get("rows", []))
        else:
            if meta["sha256"] not in state_street:
                state_street[meta["sha256"]] = state_street_cash(data)
            records = state_street[meta["sha256"]][symbol]
            observations = sorted(d for d in records if meta["first"] <= d <= meta["through"])
            days = [meta["first"], *observations, meta["through"]]
            limit = 55 if symbol == "BIL" else 120
            if not observations or any((date.fromisoformat(b) - date.fromisoformat(a)).days > limit
                                       for a, b in pairwise(days)):
                raise ValueError(f"No State Street observations for {symbol} in part of the declared range")
        actual = {day: Fraction(value) for day, value in records.items()
                  if value and meta["first"] <= day <= meta["through"]}
        reviewed = {row["date"]: Fraction(row["amount"]) for row in meta["rows"]}
        if actual != reviewed:
            raise ValueError(f"Reviewed cash does not match the {symbol} issuer workbook")
