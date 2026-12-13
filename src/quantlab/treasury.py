"""One-year Treasury XML vintages. Annual quoted percentages, never returns."""

import re
from datetime import date, datetime
from http.client import HTTPException
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

_ENDPOINT = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
_LIMIT = 2 * 1024 * 1024
_ATOM = "{http://www.w3.org/2005/Atom}"
_DATA = "{http://schemas.microsoft.com/ado/2007/08/dataservices}"
_META = "{http://schemas.microsoft.com/ado/2007/08/dataservices/metadata}"
_CURVE = {
    **{f"BC_{m}MONTH": f"par_{m}m_pct" for m in ("1", "1_5", "2", "3", "4", "6")},
    **{f"BC_{y}YEAR": f"par_{y}y_pct" for y in (1, 2, 3, 5, 7, 10, 20, 30)},
}
_WEEKS = (4, 6, 8, 13, 17, 26, 52)
_BILLS = {
    f"ROUND_B1_{field}_{week}WK_2": f"{quote}_{week}w_pct"
    for week in _WEEKS for field, quote in (("CLOSE", "discount"), ("YIELD", "coupon"))
}
_FEEDS = {
    "curve": ("yield_curve", 1990, "DailyTreasuryYieldCurveRateData", "NEW_DATE", _CURVE),
    "bills": ("bill_rates", 2002, "DailyTreasuryBillRateData", "INDEX_DATE", _BILLS),
}


def _feed(series: str):
    if series not in _FEEDS:
        raise ValueError("Expected Treasury curve or bills")
    return _FEEDS[series]


def url(series: str, year: int) -> str:
    """Build Treasury's single-year endpoint without accepting arbitrary URLs."""
    key, first, *_ = _feed(series)
    if type(year) is not int or not first <= year <= datetime.now(ZoneInfo("America/New_York")).year:
        raise ValueError(f"Treasury {series} year must be between {first} and the current year")
    return f"{_ENDPOINT}?data=daily_treasury_{key}&field_tdr_date_value={year}"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("Treasury feed redirected")


def fetch(series: str, year: int) -> tuple[str, bytes]:
    """Request one annual feed, validating its identity and year before returning raw bytes."""
    source = url(series, year)
    request = Request(source, headers={"Accept": "application/xml", "User-Agent": "QuantLab/0.1"})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=20) as response:
            if response.status != 200 or response.headers.get_content_type() not in {"application/xml", "text/xml"}:
                raise ValueError("Expected a complete Treasury XML response")
            data = response.read(_LIMIT + 1)
    except (OSError, HTTPException) as exc:
        raise ValueError("Treasury XML request failed") from exc
    today = datetime.now(ZoneInfo("America/New_York")).date()
    rows = parse(series, data)
    if int(rows[0]["date"][:4]) != year or rows[-1]["date"] > today.isoformat():
        raise ValueError("Treasury feed contains dates outside the requested period")
    return source, data


def _fields(entry: ET.Element) -> dict[str, str | None]:
    props = entry.findall(f"{_ATOM}content/{_META}properties")
    if len(props) != 1:
        raise ValueError("Expected exactly one Treasury properties element")
    fields = {}
    for item in props[0]:
        name = item.tag.removeprefix(_DATA)
        if name == item.tag or name in fields or len(item):
            raise ValueError("Duplicate or invalid Treasury field")
        null = item.get(_META + "null", "false")
        if null not in ("true", "false") or (null == "true" and item.text):
            raise ValueError("Inconsistent Treasury null field")
        fields[name] = None if null == "true" else item.text or ""
    return fields


def _observation(series: str, entry: ET.Element) -> dict:
    _, first, _, date_key, mapping = _feed(series)
    fields = _fields(entry)
    timestamp = fields.get(date_key) or ""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T00:00:00", timestamp):
        raise ValueError("Invalid Treasury observation timestamp")
    day = date.fromisoformat(timestamp[:10])
    if day.year < first or day.weekday() > 4:
        raise ValueError("Invalid Treasury observation date")
    # BC_30YEARDISPLAY can be zero even with a valid quote in BC_30YEAR.
    for key in fields.keys() - mapping.keys() - {"BC_30YEARDISPLAY"}:
        if key.startswith(("BC_", "ROUND_B1_")):
            raise ValueError(f"Unexpected Treasury rate field {key}")
    row = {"date": day.isoformat()}
    for key, label in mapping.items():
        if fields.get(key) is None:
            row[label] = None
            continue
        text = fields[key]
        if not re.fullmatch(r"-?[0-9]{1,2}(?:\.[0-9]{1,4})?", text):
            raise ValueError(f"Invalid Treasury rate in {key}")
        rate = float(text)
        if not -10 <= rate <= 30:
            raise ValueError(f"Treasury rate outside review bounds in {key}")
        row[label] = rate
    if series == "curve":
        required = ("par_3m_pct", "par_6m_pct", "par_1y_pct", "par_2y_pct",
                    "par_3y_pct", "par_5y_pct", "par_7y_pct", "par_10y_pct")
    else:
        required = ("coupon_4w_pct", "coupon_13w_pct", "coupon_26w_pct")
        for week in _WEEKS:
            if (row[f"discount_{week}w_pct"] is None) != (row[f"coupon_{week}w_pct"] is None):
                raise ValueError("Unpaired Treasury bill quotes")
    if any(row[key] is None for key in required):
        raise ValueError("Missing core Treasury rate")
    return row


def parse(series: str, data: bytes, *, legacy=False) -> list[dict]:
    """Parse a single annual XML file into ascending daily rows with nullable tenors."""
    _, _, title, *_ = _feed(series)
    if not data or len(data) > _LIMIT or b"\x00" in data or b"<!DOCTYPE" in data:
        raise ValueError("Empty, oversized or unsupported Treasury XML")
    try:
        feed = ET.fromstring(data.decode("utf-8-sig"))
    except (ET.ParseError, UnicodeError) as exc:
        raise ValueError("Invalid Treasury XML") from exc
    if feed.tag != _ATOM + "feed" or feed.findtext(_ATOM + "title") != title:
        raise ValueError("Wrong Treasury feed")
    if len(feed.findall(_ATOM + "title")) != 1 or any(
        link.get("rel") == "next" for link in feed.findall(_ATOM + "link")
    ):
        raise ValueError("Ambiguous or paginated Treasury feed")
    entries = feed.findall(_ATOM + "entry")
    if not entries or len(entries) != len(feed.findall(".//{*}entry")):
        raise ValueError("Empty or malformed Treasury entries")
    rows = sorted((_observation(series, entry) for entry in entries), key=lambda row: row["date"])
    if len({row["date"] for row in rows}) != len(rows) or rows[0]["date"][:4] != rows[-1]["date"][:4]:
        raise ValueError("Expected unique Treasury dates in a single year")
    # The sustained 52-week series resumes in June 2008. The few earlier
    # quotes in the XML need reconciliation. Keep every original in the raw blob.
    if series == "bills" and not legacy:
        for row in rows:
            if row["date"] < "2008-06-01" and row["coupon_52w_pct"] is not None:
                row["coupon_52w_pct"] = row["discount_52w_pct"] = None
                row["review_52w"] = True
    return rows


def quality(rows):
    """Report effective availability by maturity without inferring a trading calendar."""
    tenors = sorted(k for k in rows[0] if k.endswith("_pct"))
    return {
        "quoted_rows": {k: sum(r[k] is not None for r in rows) for k in tenors},
        "quarantined_52w_dates": [r["date"] for r in rows if r.get("review_52w")],
    }
