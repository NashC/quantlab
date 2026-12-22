"""Read-only A–D triage for a pinned study window. No approval or scoring."""

import argparse
from datetime import date
from fractions import Fraction
from pathlib import Path

from quantlab import research_dataset, study_registration
from quantlab.close_uncertainty import _bp
from quantlab.codec import digest, json_bytes
from quantlab.history_compare import _window
from quantlab.study_acceptance import _raw_panel

# The proposal covers only ending wealth and maximum drawdown. Daily returns,
# volatility and intermediate marks are diagnostics outside that mandate.
_LIMITS = dict(terminal_relative_bp="1", drawdown_change_bound_bp="1", peak_relative_bp="100")
_NEXT = dict(A="Submit the strict qualification for owner review",
             B="Review discrepancies and the proposed narrower mandate with the owner",
             C="Use raw closes for diagnostics and resolve the recorded blockers",
             D="Quarantine this scope and recover complete, distinct raw prices")


def exploratory_grade(*, complete_raw: bool, integrity_ok: bool = True) -> str:
    """An initial screen can grant exploratory status at most."""
    if type(complete_raw) is not bool or type(integrity_ok) is not bool:
        raise ValueError("Use explicit Boolean screen results")
    return "C" if complete_raw and integrity_ok else "D"


def _fraction(value):
    if isinstance(value, (bool, float)):
        raise ValueError("Use exact proportions and prices")
    return Fraction(value)


def _envelope(path, days, weight, alternate):
    left, right, cash, splits = path
    if alternate is None:
        alternate = cash
    if alternate.keys() != cash.keys():
        raise ValueError("Cash sensitivity requires identical ex-dates")
    dates = set(days[1:])
    if (list(left) != days or list(right) != days or not cash.keys() <= dates
            or not splits.keys() <= dates):
        raise ValueError("Expected aligned price paths with actions after entry")
    for i, day in enumerate(days):
        low, high = sorted((_fraction(left[day]), _fraction(right[day])))
        small, large = sorted((_fraction(cash.get(day, 0)), _fraction(alternate.get(day, 0))))
        split = _fraction(splits.get(day, 1))
        if low <= 0 or small < 0 or split <= 0 or (small == 0 and large != 0):
            raise ValueError("Expected positive prices and splits and nonnegative cash")
        if i == 0:
            few, many = weight / high, weight / low
            yield weight, weight
            continue
        # Mark before reinvestment. A lower price reduces today's mark yet
        # purchases more shares, so tomorrow's unit extrema use opposite prices.
        few *= split
        many *= split
        yield few * (low + small), many * (high + large)
        if large:
            few *= 1 + small / high
            many *= 1 + large / low


def hold_bounds(paths, weights, *, fee_bp=0, alternate_cash=None):
    """Bound mark and drawdown differences without disclosing portfolio outcomes.

    Each path is (primary, reference, cash, splits), keyed by session. The
    caller verifies the calendar and action evidence before using these bounds.
    A diagnostic can also vary each payment between two positive amounts at
    matching ex-dates. Omitted events require their own separate scenario.
    Initial wealth after the fee is normalized to one. Cash before entry
    therefore has relative value 1 + fee. Independent daily extrema can widen
    the bound because one path need not realize both peak and trough extrema.
    """
    fee = _fraction(fee_bp)
    weights = {s: _fraction(w) for s, w in weights.items()}
    if (not 0 <= fee < 10000 or not weights.keys() <= paths.keys()
            or any(w < 0 for w in weights.values()) or sum(weights.values()) != 1):
        raise ValueError("Expected a valid entry cost and fully invested long-only weights")
    days = list(paths[next(iter(weights))][0])
    if len(days) < 2 or days != sorted(set(days)):
        raise ValueError("Expected increasing session dates")
    alternate_cash = {} if alternate_cash is None else alternate_cash
    if not alternate_cash.keys() <= weights.keys():
        raise ValueError("Unexpected alternate cash symbol")
    envelopes = [_envelope(paths[s], days, w, alternate_cash.get(s)) for s, w in weights.items()]
    peak_lo = peak_hi = 1 + fee / 10000
    min_loss = max_loss = widest = Fraction(0)
    for marks in zip(*envelopes, strict=True):
        lo, hi = (sum(column) for column in zip(*marks))
        # A single mark cannot be both the high and low on the same date.
        # Only prior peaks can contribute a positive loss.
        min_loss = max(min_loss, 1 - hi / peak_lo)
        max_loss = max(max_loss, 1 - lo / peak_hi)
        peak_lo, peak_hi = max(peak_lo, lo), max(peak_hi, hi)
        spread = hi / lo - 1
        widest = max(widest, spread)
    return dict(terminal_relative_bp=_bp(spread), drawdown_change_bound_bp=_bp(max_loss - min_loss),
                peak_relative_bp=_bp(widest))


def _hard_stops(report):
    """Remove only reproduced sensitivity failures. Unknown findings always block."""
    stops = list(report["blockers"])
    exceptions = []
    if report["policy"]["version"] != 1 or report["policy"]["profile"] != "buy_and_hold":
        return stops + ["Grade B requires the buy-and-hold version 1 checks"], exceptions
    for symbol, item in report["sensitivity"].items():
        if item["economic"] is None or item["raw"] is None:
            stops.append(f"{symbol} requires a complete economic comparison")
            continue
        # Match one message per failed metric. Keep the absolute terminal and
        # maximum drawdown tests as well as the stricter arbitrary-path bounds.
        checks = {"raw close": item["raw"]["worst"]}
        for name in ("worst_daily", "worst_path", "annualized_volatility"):
            checks[name] = item["economic"][name]
        for label, metric in checks.items():
            message = f"{symbol}: {label} gap exceeds policy"
            if metric and metric["exceeded"] and message in stops:
                stops.remove(message)
                exceptions.append(dict(symbol=symbol, metric=label, gap_bp=metric["gap_bp"], message=message))
    return stops, exceptions


def _over_budget(name, bounds):
    return [f"{name} · {key} exceeds {limit}" for key, limit in _LIMITS.items()
            if Fraction(bounds[key]) > Fraction(limit)]


def _triage(report, values, treasury):
    inputs = report["inputs"]
    symbols, start, through = inputs["symbols"], inputs["start"], inputs["through"]
    _, days = _window(symbols, date.fromisoformat(start), date.fromisoformat(through), through)
    primary, left = _raw_panel(values["panel"], symbols, days)
    reference, right = _raw_panel(values["reference"], symbols, days)
    rules = None
    if treasury:
        if (symbols, start, through, inputs["profile"]) != (
                study_registration.SYMBOLS, study_registration.FIRST, study_registration.LAST, "buy_and_hold"):
            raise ValueError("The Treasury scope requires the exact three funds, dates and buy-and-hold profile")
        rules = study_registration.protocol()
    strict = report["status"] == "PASS" and not report["blockers"]
    if strict and (primary["blockers"] or reference["blockers"]):
        raise ValueError("Raw and strict checks disagree")
    stops, exceptions = ([], []) if strict else _hard_stops(report)
    if not strict and not report["blockers"]:
        raise ValueError("A blocked qualification requires recorded reasons")
    if not strict and (primary["blockers"] or reference["blockers"]):
        stops.append("Incomplete or repeated price paths")
    funds, paths, mixes = {}, {}, {}
    for symbol in symbols:
        # Primary raw diagnostics may survive a missing reference. A/B require
        # the entire requested scope, including cross-fund identity checks.
        # Assembly also compares against unselected tickers in the same delivery.
        # A single-symbol replay must retain those identity failures.
        evidence = report.get("funds", {}).get(symbol, {}).get("blockers", [])
        repeated = [b for b in evidence if b.startswith("Repeated ") and " history across " in b]
        grade = "A" if strict else exploratory_grade(complete_raw=symbol in left, integrity_ok=not repeated)
        funds[symbol] = dict(grade=grade, raw_blockers=primary["blockers"].get(symbol, []),
                             identity_blockers=repeated, evidence_blockers=evidence,
                             reference_blockers=reference["blockers"].get(symbol, []), bounds=None)
    if not strict and not stops:
        for symbol in symbols:
            rows = values["panel"][symbol][1:]
            paths[symbol] = (left[symbol], right[symbol], {r["date"]: r["cash"] for r in rows},
                             {r["date"]: r["split"] for r in rows})
            bounds = hold_bounds(paths, {symbol: 1})
            funds[symbol]["bounds"] = bounds
            stops.extend(_over_budget(symbol, bounds))
        if rules:
            for fee in (rules["primary_fee_bp"], rules["sensitivity_fee_bp"]):
                mixes[fee] = {}
                for name, weights in rules["weights"].items():
                    bounds = hold_bounds(paths, weights, fee_bp=fee)
                    mixes[fee][name] = bounds
                    stops.extend(_over_budget(f"{name} at {fee} bp", bounds))
        elif len(symbols) > 1:
            stops.append("Grade B requires a single fund or the fixed Treasury mixes")
        if not stops:
            for detail in funds.values():
                detail["grade"] = "B"
    grade = max(detail["grade"] for detail in funds.values())
    return dict(schema=2, purpose="research_grade_proposal", inputs=inputs, sessions=len(days),
                grade=grade, funds=funds, next_step=_NEXT[grade], blockers=stops,
                strict_status=report["status"], strict_blockers=report["blockers"],
                warnings=report["warnings"], sensitivity=report["sensitivity"],
                qualification_sha256=digest(json_bytes(report)),
                grade_b_policy=dict(version=1, status="PROPOSED", limits=dict(_LIMITS),
                                    scope="Buy-and-hold ending wealth and maximum drawdown only",
                                    treasury_protocol_sha256=digest(json_bytes(rules)) if rules else None),
                grade_b_exceptions=exceptions, mix_bounds=mixes, study_authorized=False,
                research_authorized=False, production_authorized=False)


def assess(home, events, *, snapshot, references, symbols, start, through,
           profile="buy_and_hold", reference_splits=False, treasury=False):
    """Derive a review grade from current captures. Never trust a submitted grade."""
    report, values, _ = research_dataset.assemble(
        home, events, snapshot=snapshot, references=references, symbols=symbols,
        start=start, through=through, profile=profile, reference_splits=reference_splits)
    result = _triage(report, values, treasury)
    research_dataset.check_current(home, report)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home() / ".quantlab")
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--reference", dest="references", action="append", required=True)
    parser.add_argument("--symbols", nargs="+", default=study_registration.SYMBOLS)
    parser.add_argument("--start", default=study_registration.FIRST)
    parser.add_argument("--through", default=study_registration.LAST)
    parser.add_argument("--profile", choices=("buy_and_hold", "periodic"), default="buy_and_hold")
    parser.add_argument("--reference-splits", action="store_true")
    parser.add_argument("--treasury", action="store_true", help="Check the complete Treasury mandate for Grade B")
    try:
        result = assess(**vars(parser.parse_args()))
    except (OSError, ArithmeticError, ValueError, TypeError, KeyError, IndexError) as exc:
        parser.exit(1, f"Research grading failed · {exc}\n")
    print(json_bytes(result).decode(), end="")
    if result["grade"] != "A":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
