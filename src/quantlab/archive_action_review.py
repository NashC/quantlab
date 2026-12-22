"""Read-only review of cash and split evidence on a frozen exploratory ETF matrix."""
from collections import Counter

import duckdb
import numpy as np

from quantlab import archive_matrix, archive_sensitivity, explore_eligibility, explore_inputs
from quantlab import explore_returns, world_clean_dataset, world_quality
from quantlab.historian import require


def _pinned(source, packet, values):
    data, info = explore_inputs.read_bundle(**source)
    require(packet["source"] == dict(checkpoint=data["checkpoint"], pin=info["bundle_sha256"]),
            "Mismatched pinned source")
    histories = {h["code"]: h for h in data["histories"] if h["market"] == "US"}
    days, symbols = packet["days"], packet["symbols"]
    close = np.empty((len(days), len(symbols)))
    adjusted = np.empty_like(close)
    cash, splits = np.zeros_like(close), np.ones_like(close)
    empty = {}
    for j, symbol in enumerate(symbols):
        require(symbol in histories, "Missing pinned symbol")
        report, terms = explore_eligibility.assess(histories[symbol], days)
        require(not report["blockers"] and len(terms) == len(days), "Invalid pinned action terms")
        empty[symbol] = set(report["empty_endpoints"])
        for i, row in enumerate(terms):
            close[i, j], adjusted[i, j] = row["close"], row["adjusted_close"]
            if i:
                cash[i, j], splits[i, j] = row["cash"], row["split"]
    backward, vendor = archive_sensitivity._paths(close, adjusted, cash, splits, values)
    return backward, vendor, int(np.count_nonzero(cash)), int(np.count_nonzero(splits != 1)), empty


def _local(source, packet, values):
    symbols = packet["symbols"]
    quality = world_quality.read_snapshot(source["quality"])["report"]
    with duckdb.connect(str(source["database"]), read_only=True, config=world_clean_dataset.CONFIG) as db:
        db.begin()
        backward, vendor, cash_count, split_count, _, _ = archive_sensitivity._verified(
            db, quality, packet, symbols, values)
        rows = db.execute("""
            SELECT code, kind, source_rows FROM receipts
            WHERE market='US' AND kind IN ('splits','div') AND code IN (SELECT unnest(?))
        """, [symbols]).fetchall()
        counts = {(code, kind): count for code, kind, count in rows}
        require(len(rows) == len(counts) == 2*len(symbols), "Missing or duplicate action receipt")
        empty = {s: {k for k in ("splits", "div") if counts[s, k] == 0} for s in symbols}
    return backward, vendor, cash_count, split_count, empty


def _fits(model, vendor, levels):
    # The original exact-rational qualification remains authoritative. Allow for
    # float rounding when cross-checking a path close to its one-bp boundary.
    daily = np.abs(model-vendor).max(axis=0)
    path = np.abs(np.cumprod(1+model, axis=0)-levels).max(axis=0)
    return ((daily <= explore_returns.DAILY_LIMIT_BP/10000 + 1e-12)
            & (path <= explore_returns.PATH_LIMIT_BP/10000 + 1e-12))


def _review(packet, values, backward, vendor, cash_count, split_count, empty):
    symbols = packet["symbols"]
    counts = Counter(checked=len(symbols), distributions=cash_count, splits=split_count,
                     empty_splits=0, empty_dividends=0, backward_only=0, contradictions=0,
                     unresolved_actions=0, gap_over_1bp=0, reinvested_only=0, both_fit=0)
    findings, impact = {}, {}
    for row in packet["instruments"]:
        if row["state"] != "BLOCKED":
            continue
        reasons = " ".join(row["reasons"]).lower()
        if any(s in reasons for s in ("adjusted return gap", "adjustment convention",
                                      "missing or inconsistent known split")):
            counts["contradictions"] += 1
            findings[row["code"]] = ["Reconcile conflicting adjusted closes and cash or split terms."]
        elif any(s in reasons for s in ("split", "dividend", "distribution", "div ")):
            counts["unresolved_actions"] += 1
            findings[row["code"]] = ["Check unresolved action terms, dates and source receipts."]

    levels = np.cumprod(1+vendor, axis=0)
    economic_fit = _fits(values, vendor, levels)
    discount_fit = _fits(backward, vendor, levels)
    require((economic_fit | discount_fit).all(), "Unexplained adjusted path in qualified matrix")
    gaps = 10000*np.expm1((np.log1p(backward)-np.log1p(values)).sum(axis=0))
    require(np.isfinite(gaps).all(), "Nonfinite cash convention impact")
    for j, symbol in enumerate(symbols):
        notes = []
        for kind, label in (("div","dividends"), ("splits","splits")):
            if kind in empty[symbol]:
                counts["empty_"+label] += 1
                notes.append(f"Empty {label} response. Confirm absence independently.")
        if not economic_fit[j]:
            counts["backward_only"] += 1
            notes.append("Only backward cash discounting fits. Compare with ex-date reinvestment.")
        elif not discount_fit[j]:
            counts["reinvested_only"] += 1
        else:
            counts["both_fit"] += 1
        impact[symbol] = float(gaps[j])
        if abs(gaps[j]) > 1:
            counts["gap_over_1bp"] += 1
            notes.append("Review cash convention impact above 1 bp including warm-up.")
        if notes:
            findings[symbol] = notes
    return dict(findings=findings, summary=dict(counts), impact_bp=impact)


def audit(source, days, packet, values):
    """Cross-check qualified rows without altering grades, dates, prices or decisions.

    impact_bp is 10,000 × (terminal backward-discount wealth divided by terminal
    economic reinvestment wealth minus one). Both start at the matrix anchor,
    including warm-up. Blocked instruments never receive modeled impacts.
    """
    require(packet["research_authorized"] is False and len(days) >= 2 and days == packet["days"]
            and packet["symbols"] == archive_matrix._ready(packet["instruments"]),
            "Expected frozen exploratory matrix and ordered columns")
    require(isinstance(values, np.ndarray) and not np.ma.isMaskedArray(values)
            and values.shape == (len(days)-1, len(packet["symbols"])) and values.dtype == np.float64
            and np.isfinite(values).all() and (values > -1).all(), "Invalid frozen returns")
    if not packet["symbols"]:
        require(archive_matrix._identity(source) == packet["source"], "Mismatched source")
        return _review(packet, values, values, values, 0, 0, {})
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        paths = _pinned(source, packet, values) if "bundle" in source else _local(source, packet, values)
        return _review(packet, values, *paths)
