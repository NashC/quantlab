"""Read-only, independent action evidence checks for a verified price snapshot."""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest
from quantlab.history_coverage import STARTS
from quantlab.history_sources import ISSUER_FILES, _json, _read, normalize, read_sources
from quantlab.history_validation import _series, validate_history
from quantlab.records import now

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
    if any(c.isspace() for c in meta["url"]):
        raise ValueError("Expected an issuer URL")
    source = urlsplit(meta["url"])
    hosts = _ISSUERS[symbol] + (("nasdaqtrader.com",) if kind == "splits" else ())
    if source.hostname and source.hostname.split(".")[-2:] == ["nasdaqtrader", "com"] and (
            meta["first"] != meta["through"] or not meta["rows"]):
        raise ValueError("Use a dated exchange notice only for its announced split date")
    if (source.scheme != "https" or source.query or source.fragment or source.netloc != source.hostname
            or not re.fullmatch(r"[a-z0-9.-]+", source.netloc)
            or not any(source.hostname == host or source.hostname.endswith("." + host) for host in hosts)):
        raise ValueError(f"Expected a credential-free issuer URL for {symbol}")
    name = meta["file"]
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_. -]{0,199}", name)
            or name.lower() in ("evidence.json", "receipt.json")):
        raise ValueError("Expected a local issuer filename")
    if name not in originals:
        raw = _read(folder / name)
        if not raw.strip():
            raise ValueError("Empty issuer document")
        originals[name] = digest(raw)
    if meta["sha256"] != originals[name]:
        raise ValueError("Issuer action evidence hash mismatch")
    return _ledger(meta, meta["rows"], kind)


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
            ledgers[symbol] = {kind: _issuer(folder, symbol, kind, meta, originals)
                               for kind, meta in entries.items()}
        # Existing issuer documents are independent of Marilux prices, even if
        # attached at import. Relabeling a provider file never makes it independent.
        provider_files = {sha for source in manifest.get("sources", [])
                          for name, sha in source["files"].items() if name not in ISSUER_FILES}
        if provider_files.intersection(originals.values()):
            raise ValueError("Issuer evidence reuses a price provider file")
        return "issuer", digest(raw), ledgers

    if manifest["provider"] == "EODHD":
        raise ValueError("EODHD cannot independently verify its own price feed")
    files = read_sources("EODHD", folder)
    panels, _, _, _, diagnostics = normalize("EODHD", files, now())
    receipt = _json(files["receipt.json"])
    ledgers = {}
    for symbol, panel in panels.items():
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


def _check(panel, ledgers, start, through, sessions):
    result = dict(status="UNVERIFIED", flags=[], issues=[], dividends=0, splits=0,
                  returns_checked=0, split_ratios={}, splits_verified=False, evidence={})
    issues, flags = result["issues"], result["flags"]
    if not panel:
        issues.append("Missing prices")
    events = {}
    for kind in _FIELDS:
        ledger = ledgers.get(kind)
        if ledger is None:
            issues.append(f"Missing independent {kind}")
            continue
        result["evidence"][kind] = dict(first=ledger.first, through=ledger.through, sha256=ledger.sha256,
                                         rows=len(ledger.rows))
        if ledger.review and "Secondary receipt requires review" not in issues:
            issues.append("Secondary receipt requires review")
        # Partial sources can contradict the primary record within their own span.
        # They cannot establish full coverage or certify a split-volume conversion.
        first, last = max(ledger.first, sessions[1]), min(ledger.through, through)
        observed = {k: v for k, v in ledger.rows.items() if first <= k <= last}
        discrepancies = list(_discrepancies(panel, kind, observed, first, last)) if panel else []
        flags.extend(discrepancies)
        if first > sessions[1] or last < through:
            issues.append(f"Incomplete independent {kind} coverage")
            continue
        events[kind] = observed
        result[kind] = len(observed)
        if kind == "splits":
            result["split_ratios"] = observed
            result["splits_verified"] = bool(panel and not ledger.review and not discrepancies)
    if not panel or len(events) != len(_FIELDS):
        if flags:
            result["status"] = "REVIEW"
        return result

    bars = [row for row in panel["bars"] if start <= row["date"] <= through]
    if not bars:
        issues.append("No price observations in window")
        result["status"] = "REVIEW"
        return result
    if bars[0]["date"] != start or bars[-1]["date"] != through:
        issues.append("Missing opening or closing session")
    actions = {
        kind: [{"date": day, field: value} for day, value in events[kind].items()]
        for kind, field in _FIELDS.items()
    }
    checks = validate_history(bars, **actions)
    result["returns_checked"] = checks["returns_checked"]
    if result["returns_checked"] != len(sessions) - 1:
        issues.append("Incomplete consecutive return coverage")
    # Use the same cash-convention labels as the original audit, but apply them
    # to the independent cash ledger and only to the window under review.
    from quantlab.history import _diagnostics

    labels = _diagnostics(dict(bars=bars, actions="independent", **actions), checks)
    for flag in checks["flags"]:
        if flag["reason"] == "return_gap" and flag["date"] in labels:
            flag["diagnostic"] = labels[flag["date"]]
        flags.append(flag)
    flags.sort(key=lambda item: (item["date"], item["reason"]))
    result["status"] = "REVIEW" if issues or flags else "PASS"
    return result


def verify_events(manifest: dict, panels: dict, folder: Path | None, *, start: date, through: date) -> dict:
    """Compare a replayed price snapshot to independent actions on (start, through]."""
    if manifest["provider"] not in ("Marilux", "EODHD"):
        raise ValueError("Unknown price provider")
    if not max(STARTS.values()) <= start < through <= date.fromisoformat(manifest["through"]):
        raise ValueError("Expected a bounded historical comparison window")
    calendar = xnys(start, through)
    if not calendar.is_session(start) or not calendar.is_session(through):
        raise ValueError("Action checks require XNYS session endpoints")
    sessions = [d.date().isoformat() for d in calendar.sessions_in_range(start, through)]
    source, key, ledgers = _read_evidence(folder, manifest)
    funds = {symbol: _check(panels.get(symbol), ledgers.get(symbol, {}), sessions[0], sessions[-1], sessions)
             for symbol in STARTS}
    states = {entry["status"] for entry in funds.values()}
    status = "REVIEW" if "REVIEW" in states else "UNVERIFIED" if "UNVERIFIED" in states else "PASS"
    return dict(status=status, source=source, evidence_sha256=key, funds=funds)
