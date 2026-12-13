"""Build ex-date total-return rows from independently verified action ledgers."""

from datetime import date
from fractions import Fraction
from itertools import pairwise

from quantlab.action_review import _observations
from quantlab.calendar import xnys
from quantlab.history_events import _KNOWN_SPLITS, _check
from quantlab.history_validation import _series
from quantlab.return_reconstruction import _bp, _chain, _missing_terms, _suspect_cash_days


def growth(prior_close, close, cash, split) -> Fraction:
    """Gross growth for one old share. Cash is USD per new share."""
    return Fraction(split) * (Fraction(close) + Fraction(cash)) / Fraction(prior_close)


def decimal_text(value: Fraction) -> str:
    """Round only for publication. No caller Decimal context enters the calculation."""
    return format(Fraction(value), ".50g")


def _fill(symbol, sessions, rows, ledgers):
    """Compound exact returns. Later adjacent returns can stand alone after a gap."""
    suspect = _suspect_cash_days(symbol, sessions, ledgers.get("dividends"))
    index = Fraction(1)
    rows[sessions[0]]["total_index"] = "1"
    for before, day in pairwise(sessions):
        prior, row = rows.get(before), rows.get(day)
        if row is None:
            index = None
            continue
        missing = _missing_terms(ledgers, day)
        if "dividends" not in missing and day not in suspect:
            row["cash"] = ledgers["dividends"].rows.get(day, "0")
        if "splits" not in missing:
            ratio = ledgers["splits"].rows.get(day, "1")
            known = _KNOWN_SPLITS.get(symbol, {}).get(day)
            if known is None or Fraction(ratio) == known:
                row["split"] = ratio
        if prior is None or row["cash"] is None or row["split"] is None:
            index = None
            continue
        factor = growth(prior["close"], row["close"], row["cash"], row["split"])
        row["total_return"] = decimal_text(factor - 1)
        if index is not None:
            index *= factor
            row["total_index"] = decimal_text(index)
    return index


def _assess(checks, chain, rows):
    blockers = list(checks["issues"])
    warnings = []
    if chain["missing_intervals"]:
        blockers.append("Incomplete raw, adjusted or independent action coverage")
    if chain["daily_gaps_over_one_bp"]:
        blockers.append("Adjusted return differs from economic return by more than 1 bp")
    if chain["peak_relative_gap"] and chain["peak_relative_gap"]["over_one_bp"]:
        blockers.append("Adjusted path differs from the reinvested index by more than 1 bp")

    rounding = Fraction(0)
    for flag in checks["flags"]:
        day, reason = flag["date"], flag["reason"]
        event = chain["events"].get(day)
        if reason == "dividend_mismatch" and event and not event["unavailable"]:
            cash = event["cash"]
            if cash["classification"] == "compatible_with_rounding":
                delta = abs(Fraction(cash["difference_usd"]))
                previous = rows[event["previous"]]
                impact = delta * Fraction(rows[day]["split"]) / Fraction(previous["close"])
                if delta <= Fraction("0.000005") and impact * 10_000 <= Fraction("0.01"):
                    rounding += impact
                    warnings.append(f"{day} cash difference compatible with rounding")
                    continue
        # The backward-discount convention can fail on a cash day even when
        # adjusted and economic returns agree. Neither test replaces the other.
        if (reason == "factor_gap" and event and not event["unavailable"]
                and event["cash"]["independent"] and day not in chain["daily_gaps_over_one_bp"]):
            warnings.append(f"{day} adjustment differs from backward cash discount")
            continue
        blockers.append(f"{day} {reason}")
    if rounding * 10_000 > 1:
        blockers.append("Sum of absolute rounding effects exceeds 1 bp")
    return blockers, warnings, _bp(rounding)


def _covered_omissions(checks, panel, ledgers, sessions, windows):
    """A dividend response can cover an ex-date even when the split endpoint is missing."""
    if panel["actions"] != "missing":
        return  # _check already compared both complete ledgers in both directions.
    for kind, span in windows.items():
        ledger = ledgers.get(kind)
        if not ledger or not span:
            continue
        first = max(sessions[1], ledger.first, span["first"])
        last = min(sessions[-1], ledger.through, span["through"])
        reported = {r["date"] for r in panel[kind]}
        for day, amount in ledger.rows.items():
            if first <= day <= last and day not in reported:
                checks["flags"].append(dict(date=day, reason=kind.removesuffix("s") + "_mismatch",
                                            reported=None, independent=amount))
                checks["status"] = "REVIEW"
                if kind == "splits":
                    checks["splits_verified"] = False
    checks["flags"].sort(key=lambda item: (item["date"], item["reason"]))


def reconstruct(symbol: str, bars: list[dict], ledgers: dict, *, reported=None, reported_windows=None) -> dict:
    """Use a single normalized price window and ledgers from history_events.

    The caller verifies the snapshot, evidence hashes, provenance, scope and
    adjustment anchor. Optional reported terms are comparison evidence only.
    """
    raw = {}
    adjusted = {}
    for field, series in (("close", raw), ("adjusted_close", adjusted)):
        values = [{"date": b["date"], field: b.get(field)} for b in bars
                  if field == "close" or b.get(field) is not None]
        for row, (day, _) in zip(values, _series(values, field), strict=True):
            series[day.isoformat()] = row[field]
    rows = {day: dict(date=day, close=close, adjusted_close=adjusted.get(day), cash=None,
                      split=None, total_return=None, total_index=None) for day, close in raw.items()}
    result = dict(rows=list(rows.values()), diagnostics={}, blockers=[], warnings=[])
    if len(rows) < 2:
        result["blockers"].append("Require at least two closes")
        return result

    first, last = date.fromisoformat(min(rows)), date.fromisoformat(max(rows))
    sessions = [s.date().isoformat() for s in xnys(first, last).sessions_in_range(first, last)]
    unexpected = sorted(rows.keys() - set(sessions))
    if unexpected:
        result["blockers"].append("Unexpected non-XNYS close")
        result["diagnostics"]["unexpected"] = unexpected
        return result
    panel = dict(actions="missing", dividends=[], splits=[]) if reported is None else reported.copy()
    panel["bars"] = [b for b in bars if b.get("adjusted_close") is not None]
    checks = _check(symbol, panel, ledgers, sessions, "Marilux")
    if reported_windows:
        _covered_omissions(checks, panel, ledgers, sessions, reported_windows)
    observations = _observations(symbol, panel, sessions, ledgers, checks, [], {}, [])
    chain = _chain(symbol, sessions, raw, adjusted, ledgers, observations)
    index = _fill(symbol, sessions, rows, ledgers)
    # Independently reconcile the row products with the fractional-share model.
    cumulative = chain["cumulative"]
    if (sum(r["total_return"] is not None for r in rows.values()) != chain["reconstructed"]
            or (index is None) != (cumulative is None)
            or (index is not None and _bp(index - 1) != cumulative["economic_bp"])):
        raise ValueError("Reconstructed rows disagree with share accounting")
    blockers, warnings, rounding_bp = _assess(checks, chain, rows)
    result.update(blockers=blockers, warnings=warnings, diagnostics=dict(
        independent_events=checks, rounding_abs_sum_bp=rounding_bp, **chain))
    return result
