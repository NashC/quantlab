"""Reconcile reviewed ex-date cash against supported issuer workbook formats."""

import csv
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from fractions import Fraction
from io import BytesIO, StringIO
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

from quantlab.calendar import NEW_YORK, xnys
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


def _workbook_rows(data, sheet, columns):
    """Read selected columns from a single named worksheet, independent of sheet position."""
    with ZipFile(BytesIO(data)) as book:
        def xml(name):
            if book.namelist().count(name) != 1 or book.getinfo(name).file_size > 32 * 1024**2:
                raise ValueError("Unexpected workbook member")
            raw = book.read(name)
            if b"<!" in raw:
                raise ValueError("Unexpected markup in workbook")
            try:
                return ET.fromstring(raw)
            except ET.ParseError as exc:
                raise ValueError("Malformed XML") from exc

        workbook = xml("xl/workbook.xml")
        if any(node.get("date1904", "0") not in ("0", "false") for node in workbook.findall("{*}workbookPr")):
            raise ValueError("Unsupported date system")
        rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        sheets = [s.get(rid) for s in workbook.findall("{*}sheets/{*}sheet")
                  if s.get("name") == sheet]
        if len(sheets) != 1 or not sheets[0]:
            raise ValueError(f"Expected one {sheet} worksheet")
        targets = [r.get("Target", "") for r in xml("xl/_rels/workbook.xml.rels") if r.get("Id") == sheets[0]]
        if len(targets) != 1 or not re.fullmatch(r"worksheets/sheet\d+\.xml", targets[0]):
            raise ValueError("Unknown worksheet relationship")
        strings = ["".join(node.itertext()) for node in xml("xl/sharedStrings.xml")]
        rows = xml("xl/" + targets[0]).findall("{*}sheetData/{*}row")
    for row in rows:
        cells = {}
        row_number = row.get("r")
        for cell in row.findall("{*}c"):
            address = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", cell.get("r", ""))
            if not address:
                raise ValueError("Missing or invalid cell address")
            col, number = address.groups()
            if col not in columns:
                continue
            if row_number is None:
                row_number = number
            if number != row_number or len(cell.findall("{*}v")) > 1:
                raise ValueError("Ambiguous worksheet row or cell value")
            if col in cells or cell.get("t", "n") not in ("s", "n"):
                raise ValueError("Unexpected cell format")
            if cell.find("{*}f") is not None:
                cells["formula"] = True
            value = cell.findtext("{*}v") or ""
            if cell.get("t") == "s":
                if not value.isdecimal() or int(value) >= len(strings):
                    raise ValueError("Invalid shared string")
                value = strings[int(value)]
            cells[col] = value
        yield cells


def _invesco(data, meta):
    year = meta["first"][:4]
    if meta["through"][:4] != year:
        raise ValueError("An Invesco annual report cannot cover multiple years")
    values, headers = {}, []
    identity = ("Invesco QQQ Trust", "46090E103", "QQQ")
    for cells in _workbook_rows(data, "Primary ICI Report", tuple("ABCDHJM")):
        if len(headers) < 20:
            headers.append({} if cells.get("formula") else cells)
        fund = tuple(cells.get(k) for k in "ABC")
        if not any(a == b for a, b in zip(fund, identity)):
            continue
        if fund != identity or cells.get("D") or cells.get("formula"):
            raise ValueError("Wrong or estimated QQQ distribution")
        stamp, cash = cells.get("H", ""), cells.get("J", "")
        if re.fullmatch(r"\d{5}", stamp):
            day = date(1899, 12, 30) + timedelta(days=int(stamp))
        else:
            day = datetime.strptime(stamp, "%m/%d/%Y").date()
        if str(day.year) != year or day.isoformat() in values or not re.fullmatch(r"\d{1,6}(?:\.\d{1,20})?", cash):
            raise ValueError("Invalid or duplicate QQQ distribution")
        # Match the five-place value or its exact 17-digit Excel serialization.
        # An absolute tolerance could accept an adjacent binary64 value.
        exact = Fraction(cash)
        amount = Fraction(round(exact * 100000), 100000)
        if amount <= 0 or exact not in (amount, Fraction(format(float(amount), ".17g"))):
            raise ValueError("Unexpected QQQ cash precision")
        values[day.isoformat()] = amount
    expected = ("Ticker Symbol", "Ex-Dividend Date", "Total Distribution Per Share (11+12+13)")
    for i, row in enumerate(headers):
        if tuple(row.get(k) for k in "CHJ") == expected and row.get("M", "").startswith(year + " (Current Year)"):
            break
        if (i >= 2 and tuple(row.get(k) for k in "CHJ") == ("Ticker", "Ex-Dividend", "Per Share")
                and headers[i-2].get("J") == "Total" and headers[i-1].get("J") == "Distribution"
                and headers[i-1].get("M") == year):
            break
    else:
        raise ValueError("Unknown Invesco distribution columns or year")
    if not values:
        raise ValueError("Missing QQQ distributions")
    return values


VNQ_EXPORT = "Distribution_Real_Estate_ETF.csv"
VNQ_URL = "https://advisors.vanguard.com/investments/products/vnq/vanguard-real-estate-etf"


def is_vanguard_distribution(data):
    title = b"Real Estate ETF (VNQ)"
    start = 3 if data.startswith(b"\xef\xbb\xbf") else 0
    return data[start:] == title if len(data) == start + len(title) else data.startswith(
        (title + b"\n", title + b"\r\n"), start
    )


def vanguard_distributions(data):
    """Read Vanguard's VNQ component export without letting spreadsheet display precision set cash."""
    rows = iter(csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True))
    if next(rows, None) != ["Real Estate ETF (VNQ)"] or next(rows, None) != []:
        raise ValueError("Expected the Vanguard Real Estate ETF export")
    note = next(rows, [])
    header = ["TYPE", "$/SHARE", "PAYABLE DATE", "RECORD DATE", "EX-DIVIDEND DATE"]
    if (len(note) != 1 or not note[0].startswith("Note: Microsoft Excel") or next(rows, None) != []
            or next(rows, None) != header):
        raise ValueError("Unknown Vanguard distribution header")
    payments = {}
    for row in rows:
        if not row:
            break
        if len(row) != 5 or row[0] not in {"Income", "Return of Capital", "Long-term Capital Gain", "1250"}:
            raise ValueError("Unexpected Vanguard component")
        if not re.fullmatch(r"\$\d{1,12}\.\d{6}", row[1]) or not all(
                re.fullmatch(r"\d\d/\d\d/\d{4}", text) for text in row[2:]):
            raise ValueError("Invalid Vanguard distribution")
        pay, record, ex = (datetime.strptime(text, "%m/%d/%Y").date().isoformat() for text in row[2:])
        entry = payments.setdefault(ex, dict(pay=pay, record=record, components={}))
        if (not ex <= record <= pay or entry["pay"] != pay or entry["record"] != record
                or row[0] in entry["components"]):
            raise ValueError("Duplicate or inconsistent Vanguard components")
        entry["components"][row[0]] = row[1][1:]
    footer = next(rows, [])
    if (not payments or len(footer) != 1 or not footer[0].startswith("For more information about Vanguard funds")
            or any(rows)):
        raise ValueError("Incomplete Vanguard distribution export")
    return payments


def _vanguard(data, meta):
    payments = vanguard_distributions(data)
    if not min(payments) <= meta["first"] <= meta["through"] <= max(payments):
        raise ValueError("Vanguard evidence exceeds observed ex-dates")
    return {day: sum(Fraction(x) for x in row["components"].values()) for day, row in payments.items()}


def _cash_reports(funds):
    for symbol, entries in funds.items():
        cash = entries.get("dividends")
        if not cash:
            continue
        splits = entries.get("splits", {})
        events = [row for period in splits.get("periods", [splits]) for row in period.get("rows", [])]
        for meta in cash.get("periods", [cash]):
            yield symbol, meta, events


def check_workbooks(folder: Path, funds: dict) -> None:
    """Check exact dates and amounts for recognized issuer files after validating metadata."""
    state_street = {}
    for symbol, meta, splits in _cash_reports(funds):
        path = folder / meta["file"]
        ishares = symbol in _NAMES and path.suffix.lower() == ".xls"
        ssga = symbol in ("SPY", "BIL") and path.suffix.lower() == ".xlsx"
        invesco = symbol == "QQQ" and path.suffix.lower() == ".xlsx"
        if not (ishares or ssga or invesco or symbol == "VNQ"):
            continue
        data = _read(path)
        vanguard = symbol == "VNQ" and (
            path.name == VNQ_EXPORT or (meta.get("url") or "").rstrip("/") == VNQ_URL
            or is_vanguard_distribution(data)
        )
        if not (ishares or ssga or invesco or vanguard):
            continue
        if digest(data) != meta["sha256"]:
            raise ValueError("Issuer workbook changed during verification")
        if vanguard:
            records = _vanguard(data, meta)
        elif invesco:
            records = _invesco(data, meta)
        elif ishares:
            if "received" in meta:
                # An old vintage cannot already reflect a later split.
                vintage = datetime.fromisoformat(meta["received"]).astimezone(NEW_YORK).date().isoformat()
                splits = [row for row in splits if row["date"] <= vintage]
            records = _ishares(data, symbol, meta, splits)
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


def gld_prices(data):
    """Read literal sponsor closes and volumes, leaving holiday rows absent."""
    rows = _workbook_rows(data, "US GLD Historical Archive", ("A", "B", "H"))
    if next(rows, None) != dict(A="Date", B="Closing Price", H="Daily Share Volume"):
        raise ValueError("Unexpected GLD price columns")
    result = []
    previous = None
    for row in rows:
        if row.keys() != {"A", "B", "H"} or not re.fullmatch(r"\d{1,2}-[A-Z][a-z]{2}-\d{4}", row["A"]):
            raise ValueError("Unexpected GLD price row")
        number, month, year = row["A"].split("-")
        day = date(int(year), _MONTHS.index(month) + 1, int(number)).isoformat()
        if previous and previous >= day:
            raise ValueError("Expected unique ascending GLD dates")
        previous = day
        if row["B"] == row["H"] == "US Holiday":
            continue
        if any(not re.fullmatch(r"[0-9]*\.?[0-9]+", row[k]) or len(row[k]) > 38 for k in ("B", "H")):
            raise ValueError("Unexpected GLD price or volume")
        result.append(dict(date=day, close=row["B"], volume=row["H"]))
    if not result:
        raise ValueError("Missing GLD prices")
    return result
