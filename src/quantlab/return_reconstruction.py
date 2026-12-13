"""Reinvest independent ex-date cash at raw closes, without splicing vintages."""

from collections import Counter
from datetime import date
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from quantlab.action_resolution import _cash, _impact
from quantlab.action_review import _inputs, _observations
from quantlab.calendar import xnys
from quantlab.codec import json_bytes
from quantlab.history_coverage import STARTS
from quantlab.history_events import _CASH_GAPS, _KNOWN_SPLITS, _check
from quantlab.history_qualification import _adjusted_export, _price_flags, _retrieval_issue
from quantlab.history_reconcile import _return_bp


def _bp(gap):
    """Avoid rounding a near miss or breach onto the exact 1 bp threshold."""
    value = gap * 10000
    with localcontext(Context(prec=12)) as context:
        scaled = Decimal(value.numerator) / Decimal(value.denominator)
        if abs(scaled) == 1 and abs(value) != 1:
            # Resolve the distance to one, even for a long exact share ledger.
            delta = abs(abs(value) - 1)
            context.prec = 2 - (Decimal(delta.numerator) / Decimal(delta.denominator)).adjusted()
            scaled = Decimal(value.numerator) / Decimal(value.denominator)
        return str(scaled)


def _missing_terms(ledgers, day):
    """List unsupported actions. Zero cash requires actual coverage."""
    missing = []
    for name in ("dividends", "splits"):
        ledger = ledgers.get(name)
        if (not ledger or not ledger.first <= day <= ledger.through
                or ledger.provisional(day, day)):
            missing.append(name)
    return missing


def _suspect_cash_days(symbol, sessions, ledger):
    """Do not silently reinvest zero through suspiciously long gaps in a cash schedule."""
    if ledger is None or symbol not in _CASH_GAPS:
        return set()
    left, right = max(sessions[1], ledger.first), min(sessions[-1], ledger.through)
    observed = [day for day in ledger.rows if left <= day <= right]
    days = set()
    for start, end in pairwise([left, *observed, right]):
        if (date.fromisoformat(end) - date.fromisoformat(start)).days > _CASH_GAPS[symbol]:
            days.update(day for day in sessions[1:] if start <= day <= end and day not in ledger.rows)
    return days


def _chain(symbol, sessions, raw, adjusted, ledgers, observations):
    """Start with one old share. Only an unbroken primary path can compound."""
    shares = Fraction(1)
    coverage = Counter()
    first_gap, events, breaches = {}, {}, []
    paired, checked, conditional, conditional_pairs = 0, 0, 0, 0
    max_gap = None
    peak_gap = peak_date = None
    suspect = _suspect_cash_days(symbol, sessions, ledgers.get("dividends"))
    dividends = ledgers["dividends"].rows if "dividends" in ledgers else {}
    splits = ledgers["splits"].rows if "splits" in ledgers else {}
    for prior, day in pairwise(sessions):
        row = observations.get(day)
        missing = _missing_terms(ledgers, day)
        if day in suspect:
            missing.append("cash_schedule_gap")
        cash, split = dividends.get(day), splits.get(day)
        known = _KNOWN_SPLITS.get(symbol, {}).get(day)
        if known is not None and "splits" not in missing and Fraction(split or "1") != known:
            missing.append("known_split_conflict")
        if prior not in raw or day not in raw:
            missing.append("raw_pair")
        compare = prior in adjusted and day in adjusted
        if not compare:
            coverage["adjusted_pair"] += 1
            first_gap.setdefault("adjusted_pair", day)
        for reason in missing:
            coverage[reason] += 1
            first_gap.setdefault(reason, day)
        if missing:
            shares = None
        assume = bool(missing == ["splits"] and row and "splits" in row["uncovered"] and cash
                      and not split and not row["reported_split"] and known is None)
        if row:
            reasons = {flag["reason"] for flag in row["flags"]}
            amounts = _cash(row, reasons)
            events[day] = dict(previous=prior, flags=sorted(reasons), cash=amounts, split=split,
                               unavailable=missing, assumption="no_simultaneous_split" if assume else None,
                               economic_bp=None, price_only_bp=None, backward_bp=None,
                               cash_sensitivity_bp=None, comparison=None)
        if missing and not assume:
            continue
        # Price and share accounting do not consult the provider's adjusted price.
        previous, close = Fraction(raw[prior]), Fraction(raw[day])
        ratio, amount = Fraction(split or "1"), Fraction(cash or "0")
        new_shares = ratio + ratio * amount / close
        economic = new_shares * close / previous
        if shares is not None:
            shares *= new_shares
        if assume:
            conditional += 1
        else:
            checked += 1
        if row:
            event = events[day]
            event["economic_bp"] = _return_bp(economic)
            event["price_only_bp"] = _return_bp(close / previous)
            basis = previous - ratio * amount
            if basis > 0:
                event["backward_bp"] = _return_bp(ratio * close / basis)
            if amounts["difference_usd"] is not None:
                delta = Fraction(amounts["difference_usd"])
                event["cash_sensitivity_bp"] = _bp(delta * ratio / previous)
            elif amounts["classification"] in ("independent_only", "provider_only"):
                # Increment from including the observed payment, never a claim of a zero.
                single = Fraction(amounts["independent"] or amounts["reported"])
                event["cash_sensitivity_bp"] = _bp(single * ratio / previous)
        if not compare:
            continue
        gap = Fraction(adjusted[day]) / Fraction(adjusted[prior]) - economic
        if row:
            event["comparison"] = _impact(row, amounts)
        if abs(gap) * 10000 > 1:
            breaches.append(day)
        if assume:
            conditional_pairs += 1
        else:
            paired += 1
            max_gap = max(abs(gap), max_gap or 0)
            # A path can diverge then converge by the final close. Only compare
            # through the unbroken prefix, never restart after a missing interval.
            if shares is not None and "adjusted_pair" not in coverage:
                relative = (Fraction(adjusted[day]) * Fraction(raw[sessions[0]]) /
                            (Fraction(adjusted[sessions[0]]) * shares * close) - 1)
                if peak_gap is None or abs(relative) > abs(peak_gap):
                    peak_gap, peak_date = relative, day

    cumulative = None
    if shares is not None:
        start, end = sessions[0], sessions[-1]
        growth = shares * Fraction(raw[end]) / Fraction(raw[start])
        cumulative = dict(economic_bp=_bp(growth - 1), adjusted_bp=None, adjusted_minus_economic_bp=None,
                          relative_gap_bp=None, relative_gap_over_one_bp=None)
        if paired == len(sessions) - 1:
            observed = Fraction(adjusted[end]) / Fraction(adjusted[start])
            relative = observed / growth
            cumulative.update(adjusted_bp=_bp(observed - 1), relative_gap_bp=_bp(relative - 1),
                              relative_gap_over_one_bp=abs(relative - 1) * 10000 > 1,
                              adjusted_minus_economic_bp=_bp(observed - growth))
    return dict(intervals=len(sessions) - 1, reconstructed=checked, compared=paired,
                conditional_cash_intervals=conditional, conditional_compared=conditional_pairs,
                missing_intervals=dict(coverage),
                first_missing=first_gap, cumulative=cumulative, events=events,
                peak_relative_gap=(dict(date=peak_date, signed_bp=_bp(peak_gap),
                                        over_one_bp=abs(peak_gap) * 10000 > 1)
                                   if peak_gap is not None else None),
                max_abs_daily_gap_bp=_bp(max_gap) if max_gap is not None else None,
                daily_gaps_over_one_bp=breaches)


def reconstruct(home, *, kind, key, symbol, evidence, start=None, through=None):
    """Replay one capture and compare an independent single-fund distribution scenario."""
    raw = {}
    manifest, panel, (source, fingerprint, funds), flags, warnings = _inputs(
        home, kind, key, symbol, evidence, raw_closes=raw)
    if symbol not in funds:
        raise ValueError("Supply independent evidence for the selected ETF")
    first, cutoff = max(STARTS.values()), date.fromisoformat(manifest["through"])
    for boundary in (start, through):
        if boundary is not None and (type(boundary) is not date or not raw
                                     or not min(raw) <= boundary.isoformat() <= max(raw)):
            raise ValueError("Requested boundary outside the available raw closes")
    start = first if start is None else start
    end = cutoff if through is None else through
    if not first <= start < end <= cutoff:
        raise ValueError("Select at least two ordered closes within the capture window")
    cal = xnys(start, cutoff)
    if not cal.is_session(start) or not cal.is_session(end):
        raise ValueError("Use XNYS session endpoints")
    sessions = [d.date().isoformat() for d in cal.sessions_in_range(start, end)]
    flags = [flag for flag in flags if sessions[0] < flag["date"] <= sessions[-1]
             or flag["date"] == sessions[0] and flag["reason"] == "inconsistent_ohlc_adjustment"]
    if kind == "inventory":
        warnings.append("Staged delivery has no verified retrieval time")
    else:
        receipt = next(entry for entry in manifest["sources"] if symbol in entry["symbols"])
        issue = _retrieval_issue(receipt, cal.session_open(cal.next_session(cutoff))
                                 if manifest["provider"] == "Marilux" else None)
        if issue:
            warnings.append(issue)
        if manifest["provider"] == "Marilux":
            export = _adjusted_export(home / "history" / "objects", [receipt])
            anchor = cutoff.isoformat() if issue is None else None
            if anchor and anchor not in raw:
                warnings.append("Missing terminal price anchor at capture cutoff")
            bars = [row for row in panel["bars"]
                    if sessions[0] <= row["date"] <= sessions[-1] or row["date"] == anchor]
            flags.extend(_price_flags(symbol, bars, export, anchor))
    ledgers = funds[symbol]
    checks = _check(symbol, panel, ledgers, sessions, manifest["provider"])
    observations = _observations(symbol, panel, sessions, ledgers, checks, flags, {}, warnings)
    adjusted = {row["date"]: row["adjusted_close"] for row in panel["bars"]}
    analysis = _chain(symbol, sessions, raw, adjusted, ledgers, observations)
    status = "COMPARED"
    if analysis["missing_intervals"]:
        status = "INCOMPLETE"
    elif (warnings or flags or checks["status"] != "PASS" or analysis["daily_gaps_over_one_bp"]
          or analysis["peak_relative_gap"]["over_one_bp"]):
        status = "REVIEW"
    return dict(schema=1, purpose="return_reconstruction_only", research_authorized=False,
                symbol=symbol, start=sessions[0], through=sessions[-1], status=status,
                input_kind=kind, input_sha256=key, provider=manifest["provider"],
                observed_at_utc=manifest["observed_at_utc"], evidence_source=source,
                evidence_sha256=fingerprint, source_warnings=warnings, source_flags=flags,
                independent_events=checks, **analysis)


def arguments(commands):
    parser = commands.add_parser("return-reconstruction", help="Audit raw closes with independently reinvested cash")
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument("--snapshot")
    origin.add_argument("--inventory")
    parser.add_argument("--symbol", required=True, choices=sorted(STARTS))
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--start", type=date.fromisoformat, help="Opening XNYS close, default 2007-05-30")
    parser.add_argument("--through", type=date.fromisoformat, help="Final XNYS close, default capture cutoff")


def run(args, home):
    kind = "snapshot" if args.snapshot is not None else "inventory"
    report = reconstruct(home, kind=kind, key=getattr(args, kind), symbol=args.symbol, evidence=args.events,
                         start=args.start, through=args.through)
    print(json_bytes(report).decode(), end="")
    if report["status"] != "COMPARED":
        raise SystemExit(2)
