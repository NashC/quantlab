"""Read-only, independent action evidence checks for a verified price snapshot."""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from urllib.parse import unquote, urlsplit

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.history_coverage import STARTS, panel_symbols
from quantlab.history_sources import BIL_SPLIT, ISSUER_FILES, _json, _read, normalize, read_sources
from quantlab.history_validation import _series, validate_history
from quantlab.history_workbooks import check_workbooks, is_vanguard_distribution
from quantlab.records import now

# Calendar-day investigation thresholds. BIL can legitimately pay zero for
# long stretches. Its zero-dollar issuer observations are checked separately.
_CASH_GAPS = {"IEF": 55, "TLT": 55, "SPY": 120, "IWM": 120, "QQQ": 120, "VNQ": 120,
              "EFA": 400, "EEM": 400}

# Dated records in HISTORY_EVENTS.md and HISTORY_QUALIFICATION.md. These are cross-checks,
# never replacements for missing event evidence.
_KNOWN_SPLITS = {
    "BIL": {BIL_SPLIT: Decimal("0.5")},
    "EEM": {"2005-06-09": Decimal(3), "2008-07-24": Decimal(3)},
    "EFA": {"2005-06-09": Decimal(3)},
    "IWM": {"2005-06-09": Decimal(2)},
}
_ISHARES = ("ishares.com", "blackrock.com")
_ISSUERS = {
    "SPY": ("ssga.com",), "BIL": ("ssga.com",), "GLD": ("ssga.com", "spdrgoldshares.com"),
    "QQQ": ("invesco.com",), "VNQ": ("vanguard.com",),
    "IWM": _ISHARES, "EFA": _ISHARES, "EEM": _ISHARES, "IEF": _ISHARES, "TLT": _ISHARES,
}
_BASIS = {"dividends": "ex_date_usd_per_new_share", "splits": "new_per_old"}
_FIELDS = {"dividends": "amount", "splits": "ratio"}


@dataclass(frozen=True)
class _Ledger:
    first: str
    through: str
    sha256: str
    rows: dict[str, str]
    review: bool = False
    documents: tuple[str, ...] = ()
    scheduled_dates: tuple[str, ...] = ()

    def provisional(self, first, last):
        if self.scheduled_dates:
            return any(first <= day <= last for day in self.scheduled_dates)
        return self.review


def _ledger(meta, rows, kind, review=False):
    first, last = meta["first"], meta["through"]
    left, right = date.fromisoformat(first), date.fromisoformat(last)
    when = datetime.fromisoformat(meta["received"])
    if (first != left.isoformat() or last != right.isoformat() or when.utcoffset() != timedelta(0)
            or when > now() or not date(1990, 1, 1) <= left <= right <= when.astimezone(NEW_YORK).date()):
        raise ValueError("Invalid event evidence interval or UTC receipt time")
    calendar = xnys(left, right)
    if calendar.is_session(right) and calendar.session_close(right) > when:
        raise ValueError("Action evidence predates the requested close")
    field = _FIELDS[kind]
    for day, (value,) in _series(rows, field):
        if not left <= day <= right or not calendar.is_session(day):
            raise ValueError("Ex-date outside declared regular sessions")
        if kind == "splits" and value == 1:
            raise ValueError("Split must change share count")
    return _Ledger(first, last, meta["sha256"], {row["date"]: row[field] for row in rows}, review)


def _issuer(folder, symbol, kind, meta, originals):
    expected = {"first", "through", "received", "basis", "file", "sha256", "url", "rows"}
    if (not isinstance(meta, dict) or meta.keys() != expected or meta["basis"] != _BASIS[kind]
            or not all(isinstance(meta[key], str) for key in expected - {"rows"})):
        raise ValueError(f"Expected {_BASIS[kind]} and complete provenance for {symbol}")
    if any(c.isspace() or ord(c) < 32 for c in meta["url"]):
        raise ValueError("Expected an issuer URL")
    source = urlsplit(meta["url"])
    hosts = _ISSUERS[symbol] + (("nasdaqtrader.com",) if kind == "splits" else ())
    if source.hostname and source.hostname.split(".")[-2:] == ["nasdaqtrader", "com"] and (
            meta["first"] != meta["through"] or not meta["rows"]):
        raise ValueError("Use a dated exchange notice only for its announced split date")
    if (source.scheme != "https" or source.query or source.fragment or source.netloc != source.hostname
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                       for label in source.netloc.split("."))
            or not any(source.hostname == host or source.hostname.endswith("." + host) for host in hosts)):
        raise ValueError(f"Expected a credential-free issuer URL for {symbol}")
    name = meta["file"]
    if kind == "dividends":
        expected_suffix = ".xls" if symbol in ("IWM", "EFA", "EEM", "IEF", "TLT") else ".xlsx"
        if (symbol not in ("VNQ", "GLD") and unquote(source.path).lower().endswith(expected_suffix)
                and not name.lower().endswith(expected_suffix)):
            raise ValueError("Retain the issuer workbook extension for verification")
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_. -]{0,199}", name)
            or name.lower() in ("evidence.json", "receipt.json")):
        raise ValueError("Expected a local issuer filename")
    if name not in originals:
        raw = _read(folder / name)
        if not raw.strip():
            raise ValueError("Empty issuer document")
        originals[name] = digest(raw), is_vanguard_distribution(raw)
    fingerprint, vnq_distribution = originals[name]
    if vnq_distribution and (symbol != "VNQ" or kind != "dividends"):
        raise ValueError("Vanguard VNQ distribution export is only dividend evidence for VNQ")
    if meta["sha256"] != fingerprint:
        raise ValueError("Issuer action evidence hash mismatch")
    return _ledger(meta, meta["rows"], kind)


def _periods(folder, symbol, kind, periods, originals):
    """Join consecutive reports only after validating each independent source."""
    cash = kind == "dividends"
    if cash and symbol not in ("QQQ", "VNQ", "SPY", "IEF", "BIL"):
        raise ValueError("Unsupported multi-period cash ledger")
    if not isinstance(periods, list) or not 1 <= len(periods) <= 40:
        raise ValueError("Expected 1–40 issuer periods")
    rows, sources, scheduled = {}, [], []
    prior = None
    for period in periods:
        if not isinstance(period, dict):
            raise ValueError("Expected reviewed issuer period")
        primary = {k: v for k, v in period.items() if k != "schedule"}
        item = _issuer(folder, symbol, kind, primary, originals)
        if cash and not item.rows and not (symbol == "BIL" and primary["file"].lower().endswith(".xlsx")):
            raise ValueError("Each cash period requires actual distributions or BIL workbook observations")
        if prior and (date.fromisoformat(item.first) - date.fromisoformat(prior)).days != 1:
            raise ValueError("Issuer periods must be contiguous and ordered without overlap")
        prior = item.through
        rows.update(item.rows)
        documents = [primary]
        if "schedule" in period:
            schedule = period["schedule"]
            if (not cash or symbol not in ("QQQ", "VNQ") or not isinstance(schedule, dict)
                    or schedule.keys() != {"file", "url", "received", "sha256", "ex_dates"}
                    or schedule["ex_dates"] != list(item.rows)):
                raise ValueError("Schedule must corroborate each reviewed ex-date exactly")
            supplement = {**primary, **{k: v for k, v in schedule.items() if k != "ex_dates"}}
            _issuer(folder, symbol, "dividends", supplement, originals)
            documents.append(supplement)
            scheduled.extend(item.rows)
        for doc in documents:
            if doc["sha256"] in sources:
                raise ValueError("Expected distinct issuer documents")
            sources.append(doc["sha256"])
    return _Ledger(periods[0]["first"], prior, digest(json_bytes(periods)), rows,
                   review=bool(scheduled), documents=tuple(sources), scheduled_dates=tuple(scheduled))


def _document_roles(manifest, *records):
    """Detect known source reuse by digest, independent of the local filename."""
    files = [entry["files"] for entry in manifest.get("sources", [])]
    provider = {sha for group in files for name, sha in group.items() if name not in ISSUER_FILES}
    notices = {group["split.pdf"] for group in files if "split.pdf" in group}
    receipts = {group["receipts.json"] for group in files if "receipts.json" in group}
    distributions = {group["distributions.xlsx"] for group in files if "distributions.xlsx" in group}
    cash_only = set(distributions)
    notice = "spdr-bloomberg-barclays-1-3-month-t-bill-etf-2017-form-8937.pdf"
    documents = []
    for funds in records:
        for symbol, kind, meta in _documents(funds):
            documents.append((symbol, kind, meta))
            name = meta["file"].lower()
            path = unquote(urlsplit(meta["url"]).path).lower().rstrip("/")
            if notice in (path.split("/")[-1], name):
                notices.add(meta["sha256"])
            if kind == "dividends" and (
                    "periods" in funds[symbol][kind]
                    or (_ISSUERS[symbol] == _ISHARES and name.endswith(".xls"))
                    or (symbol in ("SPY", "BIL", "QQQ") and name.endswith(".xlsx"))):
                cash_only.add(meta["sha256"])
    for symbol, kind, meta in documents:
        sha = meta["sha256"]
        if sha in provider:
            raise ValueError("Issuer evidence reuses a price provider file")
        if sha in receipts:
            raise ValueError("An import receipt is not an issuer action document")
        if sha in cash_only and kind != "dividends":
            raise ValueError("Distribution workbook cannot certify splits")
        if sha in distributions and (symbol not in ("SPY", "BIL") or not meta["file"].lower().endswith(".xlsx")):
            raise ValueError("Use the original SPY/BIL workbook format")
        if sha in notices and not (
                symbol == "BIL" and kind == "splits" and meta["first"] == meta["through"] == BIL_SPLIT
                and meta["rows"] and Decimal(meta["rows"][0]["ratio"]) == Decimal("0.5")):
            raise ValueError("BIL notice supports only the announced reverse split")


def _documents(funds):
    for symbol, fund in funds.items():
        for kind, ledger in fund.items():
            for item in ledger.get("periods", [ledger]):
                yield symbol, kind, item
                if "schedule" in item:
                    yield symbol, kind, item["schedule"]


def _issuer_documents(record):
    """Iterate all source and schedule references in a validated issuer manifest."""
    for _, _, document in _documents(record["funds"]):
        yield document


def _response_sessions(meta):
    first, last = (date.fromisoformat(meta[name]) for name in ("first", "through"))
    return [day.date().isoformat() for day in xnys(first, last).sessions_in_range(first, last)]


def _check_action_window(symbol, panel, receipt):
    """Require a corresponding observed market session before relying on a silent endpoint."""
    files = receipt["files"]
    price_days = _response_sessions(files[f"{symbol}-eod.json"])
    if not price_days or [bar["date"] for bar in panel["bars"]] != price_days:
        raise ValueError(f"Incomplete EODHD price calendar for {symbol} action evidence")
    for bar in panel["bars"]:
        op, high, low, close = (Decimal(bar[k]) for k in ("open", "high", "low", "close"))
        if not low <= min(op, close) <= max(op, close) <= high:
            raise ValueError(f"Inconsistent EODHD price bar for {symbol} action evidence")
    for kind in ("div", "splits"):
        meta = files.get(f"{symbol}-{kind}.json")
        if meta:
            days = _response_sessions(meta)
            # A Saturday split request can legitimately end after Friday's final bar.
            if not days or days[0] < price_days[0] or days[-1] > price_days[-1]:
                raise ValueError(f"EODHD {symbol} {kind} window lacks matching price sessions")


def _read_evidence(folder, manifest):
    if folder is None:
        return None, None, {}
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Expected a local action evidence directory")
    records = [path for path in (folder / "evidence.json", folder / "receipt.json")
               if path.exists() or path.is_symlink()]
    if len(records) != 1:
        raise ValueError("Supply exactly one issuer evidence.json or EODHD receipt.json")
    if records[0].name == "evidence.json":
        raw = _read(records[0])
        record = _json(raw)
        if (not isinstance(record, dict) or record.keys() != {"schema", "funds"}
                or type(record["schema"]) is not int or record["schema"] != 1
                or not isinstance(record["funds"], dict) or not record["funds"]
                or record["funds"].keys() - STARTS.keys()):
            raise ValueError("Expected a schema 1 issuer action record for supported ETFs")
        originals, ledgers = {}, {}
        for symbol, entries in record["funds"].items():
            if not isinstance(entries, dict) or not entries or entries.keys() - _BASIS.keys():
                raise ValueError("Expected dividends or splits evidence")
            ledgers[symbol] = {}
            for kind, meta in entries.items():
                if isinstance(meta, dict) and meta.keys() == {"periods"}:
                    ledger = _periods(folder, symbol, kind, meta["periods"], originals)
                else:
                    ledger = _issuer(folder, symbol, kind, meta, originals)
                ledgers[symbol][kind] = ledger
        _document_roles(manifest, record["funds"])
        check_workbooks(folder, record["funds"])
        return "issuer", digest(raw), ledgers

    if manifest["provider"] == "EODHD":
        raise ValueError("EODHD cannot independently verify its own price feed")
    files = read_sources("EODHD", folder)
    panels, _, _, _, diagnostics = normalize("EODHD", files, now())
    if panels.keys() - STARTS.keys():
        raise ValueError("Sector and industry receipts cannot serve as study evidence")
    receipt = _json(files["receipt.json"])
    ledgers = {}
    for symbol, panel in panels.items():
        if any(f"{symbol}-{endpoint}.json" in receipt["files"] for endpoint in ("div", "splits")):
            _check_action_window(symbol, panel, receipt)
        info = diagnostics[symbol]
        review = bool(info["flagged_responses"] or info["receipt_review"])
        ledgers[symbol] = {}
        for kind, endpoint in (("dividends", "div"), ("splits", "splits")):
            meta = receipt["files"].get(f"{symbol}-{endpoint}.json")
            if meta:
                ledgers[symbol][kind] = _ledger(meta, panel[kind], kind, review)
    return "EODHD", digest(files["receipt.json"]), ledgers


def _discrepancies(panel, kind, independent, first, through):
    field = _FIELDS[kind]
    reported = {row["date"]: row[field] for row in panel[kind] if first <= row["date"] <= through}
    # A partial primary feed can contradict evidence, but silence is not a claim of zero.
    days = set(reported)
    if panel["actions"] != "missing":
        days.update(independent)
    for day in sorted(days):
        a, b = reported.get(day), independent.get(day)
        if a is None or b is None or Decimal(a) != Decimal(b):
            yield dict(date=day, reason=kind.removesuffix("s") + "_mismatch", reported=a, independent=b)


def _factor_drift(bars, sessions, events):
    """Screen for gradual factor changes on consecutive, action-free days."""
    ratios = {row["date"]: Fraction(row["adjusted_close"]) / Fraction(row["close"]) for row in bars}
    low = high = None
    for day in sessions:
        current = ratios.get(day)
        if current is None or low is None or day in events:
            low = high = current
            continue
        if max(abs(low - current), abs(high - current)) * 10000 > current:
            yield dict(date=day, reason="cumulative_factor_drift")
            low = high = current
        else:
            low, high = min(low, current), max(high, current)


def _cash_gaps(symbol, first, observed, last):
    if symbol in _CASH_GAPS:
        limit = _CASH_GAPS[symbol]
        for left, right in pairwise([first, *observed, last]):
            if (date.fromisoformat(right) - date.fromisoformat(left)).days > limit:
                yield f"Independent cash gap over {limit} days · {left} – {right}"


def _check(symbol, panel, ledgers, sessions, provider, *, split_through=None):
    start, through = sessions[0], sessions[-1]
    result = dict(status="UNVERIFIED", flags=[], issues=[], dividends=0, splits=0,
                  returns_checked=0, split_ratios={}, splits_verified=False, evidence={})
    issues, flags = result["issues"], result["flags"]
    if not panel:
        issues.append("Missing prices")
    elif provider == "EODHD" and panel["actions"] == "missing":
        issues.append("Incomplete primary EODHD action coverage")
    events = {}
    common_first, common_last = sessions[1], through
    for kind in _FIELDS:
        ledger = ledgers.get(kind)
        if ledger is None:
            issues.append(f"Missing independent {kind}")
            continue
        result["evidence"][kind] = dict(first=ledger.first, through=ledger.through, sha256=ledger.sha256,
                                         rows=len(ledger.rows))
        if ledger.documents:
            result["evidence"][kind]["document_sha256"] = list(ledger.documents)
        if ledger.provisional(sessions[1], through):
            issue = ("Confirm scheduled ex-dates against actual distributions" if ledger.documents
                     else "Secondary receipt requires review")
            if issue not in issues:
                issues.append(issue)
        # Partial sources can contradict the primary record within their own span.
        # They cannot establish full coverage or certify a split-volume conversion.
        required_end = split_through if kind == "splits" and split_through else through
        first, last = max(ledger.first, sessions[1]), min(ledger.through, required_end)
        observed = {k: v for k, v in ledger.rows.items() if first <= k <= last}
        discrepancies = list(_discrepancies(panel, kind, observed, first, last)) if panel else []
        if kind == "dividends":
            issues.extend(_cash_gaps(symbol, first, observed, last))
        if kind == "splits":
            for ex_date, ratio in _KNOWN_SPLITS.get(symbol, {}).items():
                if first <= ex_date <= last and Decimal(observed.get(ex_date, "0")) != ratio:
                    issues.append(f"Check the {symbol} split on {ex_date}")
                    discrepancies.append(dict(date=ex_date, reason="known_split_disagreement",
                                              reported=observed.get(ex_date), independent=str(ratio)))
            if required_end > through:
                # Only share units depend on splits beyond the final study close.
                result["later_split_ratios"] = {k: v for k, v in observed.items() if k > through}
                observed = {k: v for k, v in observed.items() if k <= through}
        flags.extend(discrepancies)
        common_first, common_last = max(common_first, first), min(common_last, last)
        events[kind] = observed
        if first > sessions[1] or last < required_end:
            issues.append(f"Incomplete independent {kind} coverage")
            continue
        result[kind] = len(observed)
        if kind == "splits":
            result["split_ratios"] = observed
            result["splits_verified"] = bool(panel and not ledger.review and not discrepancies)
    if not panel or len(events) != len(_FIELDS) or common_first > common_last:
        if flags:
            result["status"] = "REVIEW"
        return result

    # A partial receipt can reveal a missed payout even when the full window
    # remains unverified. Start with the close preceding its first ex-date.
    covered = [i for i, day in enumerate(sessions) if common_first <= day <= common_last]
    if not covered:
        if flags:
            result["status"] = "REVIEW"
        return result
    sessions = sessions[covered[0] - 1:covered[-1] + 1]
    partial = sessions[0] != start or sessions[-1] != through
    start, through = sessions[0], sessions[-1]
    bars = [row for row in panel["bars"] if start <= row["date"] <= through]
    if not bars:
        issues.append("No price observations in window")
        result["status"] = "REVIEW"
        return result
    if bars[0]["date"] != start or bars[-1]["date"] != through:
        issues.append("Missing opening or closing session")
    actions = {
        kind: [{"date": day, field: value} for day, value in events[kind].items() if start < day <= through]
        for kind, field in _FIELDS.items()
    }
    checks = validate_history(bars, **actions)
    if partial:
        result.update(overlap_first=start, overlap_through=through, overlap_returns_checked=checks["returns_checked"])
    else:
        result["returns_checked"] = checks["returns_checked"]
    if checks["returns_checked"] != len(sessions) - 1:
        issues.append("Incomplete consecutive return coverage")
    # Use the same cash-convention labels as the original audit, but apply them
    # to the independent cash ledger and only to the window under review.
    from quantlab.history import _diagnostics

    labels = _diagnostics(dict(bars=bars, actions="independent", **actions), checks)
    for flag in checks["flags"]:
        if flag["reason"] == "return_gap" and flag["date"] in labels:
            flag["diagnostic"] = labels[flag["date"]]
        flags.append(flag)
    flagged = {row["date"] for row in flags if row["reason"] == "factor_gap"}
    event_dates = events["dividends"].keys() | events["splits"].keys()
    flags.extend(row for row in _factor_drift(bars, sessions, event_dates) if row["date"] not in flagged)
    flags.sort(key=lambda item: (item["date"], item["reason"]))
    if not partial or flags:
        result["status"] = "REVIEW" if issues or flags else "PASS"
    return result


def verify_events(manifest: dict, panels: dict, folder: Path | None, *, start: date, through: date,
                  symbols=None, split_through: date | None = None) -> dict:
    """Compare a replayed price snapshot to independent actions on (start, through]."""
    if manifest["provider"] not in ("Marilux", "EODHD"):
        raise ValueError("Unknown price provider")
    selected = panel_symbols(symbols)
    split_through = through if split_through is None else split_through
    cutoff = date.fromisoformat(manifest["through"])
    if not max(STARTS[s] for s in selected) <= start < through <= split_through <= cutoff:
        raise ValueError("Expected a bounded historical comparison window")
    calendar = xnys(start, through)
    if not calendar.is_session(start) or not calendar.is_session(through):
        raise ValueError("Action checks require XNYS session endpoints")
    sessions = [d.date().isoformat() for d in calendar.sessions_in_range(start, through)]
    source, key, ledgers = _read_evidence(folder, manifest)
    funds = {symbol: _check(symbol, panels.get(symbol), ledgers.get(symbol, {}), sessions, manifest["provider"],
                            split_through=split_through.isoformat())
             for symbol in selected}
    states = {entry["status"] for entry in funds.values()}
    status = "REVIEW" if "REVIEW" in states else "UNVERIFIED" if "UNVERIFIED" in states else "PASS"
    return dict(status=status, source=source, evidence_sha256=key, funds=funds)
