"""Offline qualification of one verified capture for the common ten-fund window."""

import json
import tomllib
from datetime import date, datetime
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from pathlib import Path

from quantlab.calendar import xnys
from quantlab.history import _blob, verify
from quantlab.history_coverage import STARTS
from quantlab.history_events import verify_events
from quantlab.history_sources import _group, member_hashes
from quantlab.ingest import PRICE_FIELDS

_START = max(STARTS.values())


def _adjusted_export(objects, sources):
    """Read the original paired export. Normalization preserves only its adjusted close."""
    adjusted = {}
    for source in sources:
        files = source["files"]
        config = tomllib.loads(_blob(objects, files["bundle.toml"]).decode())
        name = config["adjusted_file"]
        adjusted.update(_group(name, _blob(objects, files[name]), "adj"))
    return adjusted


def _price_flags(symbol, bars, adjusted, anchor):
    """A scale error cancels from close-to-close returns. Check levels and each bar's shape."""
    flags = []
    # Compare relative errors with exact cross products, including the 1 bp boundary.
    # Input fields have at most 38 digits each and can have very different scales.
    with localcontext(Context(prec=192)):
        for raw in bars:
            day = raw["date"]
            paired = adjusted[symbol, day]
            terminal = day == anchor
            factor_top = Decimal(1) if terminal else Decimal(paired["close"])
            factor_bottom = Decimal(1) if terminal else Decimal(raw["close"])
            fields = []
            for name in ("open", "high", "low", "close"):
                expected = Decimal(raw[name]) * factor_top
                observed = Decimal(paired[name]) * factor_bottom
                if abs(observed - expected) * 10_000 > expected:
                    fields.append(name)
            if fields:
                reason = "terminal_anchor_mismatch" if terminal else "inconsistent_ohlc_adjustment"
                flags.append(dict(date=day, reason=reason, fields=fields))
    return flags


def _volume(symbol, bars, basis, adjusted, events, panel, timing_known):
    result = dict(status="UNVERIFIED", basis=basis, sessions_checked=0, flags=[])
    # Post-split volume needs splits through retrieval, including any after the price cutoff.
    if basis != "as_traded_shares" or not events["splits_verified"]:
        return result
    ratios = events["split_ratios"]
    if len(ratios) != events["splits"] or set(ratios) - {bar["date"] for bar in bars[1:]}:
        return result
    multiplier = Fraction(1)
    for bar in reversed(bars):
        day = bar["date"]
        raw = Fraction(bar["volume"])
        if day < "2026-02-23" and raw.denominator != 1:
            result["flags"].append(dict(date=day, reason="fractional_raw_volume"))
        if raw * multiplier != Fraction(adjusted[symbol, day]["volume"]):
            result["flags"].append(dict(date=day, reason="volume_unit_mismatch"))
        result["sessions_checked"] += 1
        # The ex-date bar itself is already on the new share basis.
        if day in ratios:
            multiplier *= Fraction(ratios[day])
    result["flags"].reverse()
    if result["flags"] or len(bars) != panel["expected_sessions"] or panel["gaps_by_symbol"][symbol]:
        result["status"] = "REVIEW"
    elif timing_known:
        result["status"] = "PASS"
    return result


def _retrieval_issue(source, next_open):
    if source["retrieval_basis"] == "import_upper_bound":
        return "Actual retrieval time unknown"
    if next_open is not None and datetime.fromisoformat(source["retrieval_upper_bound_utc"]) >= next_open:
        return "Adjustment basis may include splits after the cutoff"
    return None


def _fund_blockers(details, source, events, volume, panel, retrieval_issue):
    if source is None:
        return ["Missing price history"]
    start, through = panel["expected_first"], panel["expected_last"]
    blockers = []
    if panel["gaps_by_symbol"][details["coverage"]["symbol"]]:
        blockers.append("Missing XNYS sessions")
    if any(start <= day <= through for day in details["coverage"]["unexpected"]):
        blockers.append("Unexpected trading dates")
    if retrieval_issue:
        blockers.append(retrieval_issue)
    evidence = details["evidence"]
    if evidence.get("flagged_responses") or evidence.get("receipt_review"):
        blockers.append("Provider receipt requires review")
    if any(gap["end"] > start for gap in evidence.get("gaps", [])):
        blockers.append("Issuer payment schedule has gaps")

    # Keep earlier diagnostics in the manifest. For paired Marilux exports without
    # action tables, require independent reconstruction of every in-window return.
    validation = details["validation"]
    if validation["status"] == "UNVERIFIED":
        if source["volume_basis"] != "as_traded_shares":
            blockers.append("Provider action coverage incomplete")
    elif any(start < flag["date"] <= through for flag in validation["flags"]):
        blockers.append("Unresolved price or action discrepancies")
    if events["status"] != "PASS" or events["flags"] or events["issues"] or not events["splits_verified"]:
        blockers.append("Independent dividend and split checks incomplete or flagged")
    elif events["returns_checked"] != panel["expected_returns"]:
        blockers.append("Incomplete independent return reconciliation")
    if volume["basis"] == "provider_post_split_shares":
        blockers.append("As-traded volume conversion requires independent reconciliation")
    elif volume["status"] != "PASS":
        blockers.append("Share units unverified or inconsistent")
    return blockers


def _block_repeated_series(histories, funds):
    # Compare each full sequence separately. Report only the strongest match per group.
    seen = set()
    for label, fields in (("price and volume", PRICE_FIELDS), ("raw close", ("close",)),
                          ("adjusted close", ("adjusted_close",))):
        groups = {}
        for symbol, bars in histories.items():
            if len(fields) == 1 and len(bars) < 2:
                continue
            identity = tuple((row["date"], *(Decimal(row[field]) for field in fields)) for row in bars)
            groups.setdefault(identity, []).append(symbol)
        for symbols in groups.values():
            if len(symbols) > 1 and tuple(symbols) not in seen:
                seen.add(tuple(symbols))
                reason = f"Repeated {label} history across " + ", ".join(sorted(symbols))
                for symbol in symbols:
                    funds[symbol]["blockers"].append(reason)


def qualify(home: Path, key: str, *, evidence: Path | None = None) -> dict:
    """Replay a pinned snapshot before assessment. Never merge captures or write approval."""
    current = verify(home, key, current=True)
    objects = home / "history" / "objects"
    prices = json.loads(_blob(objects, current["normalized_sha256"]))
    panel = current["panel"]
    through = date.fromisoformat(current["through"])
    sources = {symbol: source for source in current["sources"] for symbol in source["symbols"]}
    blockers = list(current["issues"])
    if panel["status"] != "PASS" or panel["common_returns"] != panel["expected_returns"]:
        blockers.append("Incomplete ten-fund window")
    if through == _START:
        blockers.append("No return intervals in the window")
        events = dict(status="UNVERIFIED", source=None, evidence_sha256=None, funds={
            symbol: dict(status="UNVERIFIED", returns_checked=0, flags=[], issues=["No return intervals"],
                         dividends=0, splits=0, split_ratios={}, splits_verified=False, evidence={}) for symbol in STARTS
        })
    else:
        events = verify_events(current, prices, evidence, start=_START, through=through)

    adjusted, next_open = {}, None
    if current["provider"] == "Marilux":
        if events["source"] == "issuer":
            members = member_hashes((name, _blob(objects, sha)) for src in current["sources"]
                                    for name, sha in src["files"].items() if name.lower().endswith(".zip"))
            if any(members.intersection((entry["sha256"], *entry.get("document_sha256", [])))
                   for fund in events["funds"].values() for entry in fund["evidence"].values()):
                raise ValueError("Issuer evidence reuses a price provider ZIP member")
        adjusted = _adjusted_export(objects, current["sources"])
        calendar = xnys(through, through)
        next_open = calendar.session_open(calendar.next_session(through))
    funds, histories = {}, {}
    for symbol, details in current["funds"].items():
        source = sources.get(symbol)
        bars = [bar for bar in prices.get(symbol, {}).get("bars", []) if bar["date"] >= panel["expected_first"]]
        checks = events["funds"][symbol]
        issue = _retrieval_issue(source, next_open) if source else None
        volume = _volume(symbol, bars, source and source["volume_basis"], adjusted, checks,
                         panel, issue is None)
        reasons = _fund_blockers(details, source, checks, volume, panel, issue)
        anchor = current["through"] if issue is None else None
        flags = _price_flags(symbol, bars, adjusted, anchor) if adjusted else []
        if flags:
            reasons.append(f"Paired OHLC levels disagree beyond 1 bp on {flags[0]['date']}")
        # A copied close column can retain different volume and pre-window history.
        if bars:
            histories[symbol] = bars
        funds[symbol] = dict(blockers=reasons, volume=volume, price_flags=flags)
    _block_repeated_series(histories, funds)
    for fund in funds.values():
        fund["status"] = "BLOCKED" if fund["blockers"] else "PASS"
    passing = sum(fund["status"] == "PASS" for fund in funds.values())
    if passing != len(STARTS):
        blockers.append(f"{len(STARTS) - passing} of {len(STARTS)} funds blocked")
    if events["status"] != "PASS":
        blockers.append("Independent action evidence incomplete or flagged")

    return dict(schema=1, purpose="historical_quality_only", verified_snapshot=key,
                start=panel["expected_first"], through=current["through"], panel=panel,
                research_authorized=False, status="BLOCKED" if blockers else "PASS",
                blockers=blockers, funds=funds, funds_passing=passing,
                current_assessment=current, independent_events=events)
