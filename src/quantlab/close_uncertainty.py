"""Offline bounds on disputed closes for the proposed three-fund window. Never score a portfolio."""

import argparse
import json
import sys
from datetime import date
from fractions import Fraction
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_acquisition import _inspect
from quantlab.history_compare import _window
from quantlab.history_events import _read_evidence
from quantlab.history_inventory import _replay
from quantlab.history_sources import member_hashes
from quantlab.ief_evidence import _staged
from quantlab.research_dataset import assemble, check_current
from quantlab.research_policy import _closes
from quantlab.study_registration import FIRST, LAST, SYMBOLS
from quantlab.treasury_actions import _split_coverage


def _bp(delta):
    """Round upward to a millionth of a basis point, including exact ties."""
    if delta < 0:
        raise ValueError("Expected a nonnegative spread")
    units = -(-delta * 10**10 // 1)
    return f"{units // 10**6}.{units % 10**6:06d}"


def _signed_bp(delta):
    """Round signed differences to nearest, reserving upward rounding for bounds."""
    units = round(delta * 10**10)
    return f"{'-' if units < 0 else ''}{abs(units) // 10**6}.{abs(units) % 10**6:06d}"


def widths(days, left, right, cash):
    """Yield the exact largest/smallest mark ratio under arbitrary daily quote choices.

    The opening cost sets the initial share count. Today's mark includes today's
    cash once. Only after marking does its reinvestment affect tomorrow's units.
    Any split multiplier common to both scenarios cancels.
    """
    if (len(days) < 2 or sorted(set(days)) != list(days) or set(days) != left.keys()
            or left.keys() != right.keys() or not cash.keys() <= set(days[1:])):
        raise ValueError("Expected identical complete session calendars and in-window ex-dates")
    shares = Fraction(1)
    for i, day in enumerate(days):
        low, high = sorted((Fraction(left[day]), Fraction(right[day])))
        amount = Fraction(cash.get(day, 0))
        if low <= 0 or amount < 0:
            raise ValueError("Require positive closes and nonnegative cash")
        if i == 0:
            yield Fraction(1)
            shares = high / low
        else:
            yield shares * (high + amount) / (low + amount)
            if amount:
                shares *= (1 + amount / low) / (1 + amount / high)


def _summary(days, ratios):
    # Bound absolute drawdown movement using two different marks, in either order.
    # For any peak/trough pair, the two trough/peak ratios differ by at most a
    # factor of k. Clipping losses at zero bounds the loss change by 1 - 1/k.
    if len(days) != len(ratios) or len(days) < 2:
        raise ValueError("Expected at least two matched marks")
    a, b = sorted(ratios, reverse=True)[:2]
    return dict(terminal_relative_bp=_bp(ratios[-1] - 1), peak_relative_bp=_bp(a - 1),
                peak_date=days[ratios.index(a)] if a > 1 else None,
                drawdown_change_bound_bp=_bp(1 - 1 / (a * b)))


def _drawdown_width(days, left, right, cash, splits):
    """Bound the spread of one fund's worst loss, after validation by _fund and widths."""
    # Express the running peak in dollars per share held after reinvestment.
    # Its update increases with both its previous value and the new quote.
    # Thus the all-low and all-high histories bracket every prior peak.
    low_peak, high_peak = sorted((Fraction(left[days[0]]), Fraction(right[days[0]])))
    lower = upper = Fraction(0)
    for day in days[1:]:
        low, high = sorted((Fraction(left[day]), Fraction(right[day])))
        amount, split = Fraction(cash.get(day, 0)), Fraction(splits.get(day, 1))
        low_peak /= split
        high_peak /= split
        lower = max(lower, 1 - (high + amount) / low_peak)
        upper = max(upper, 1 - (low + amount) / high_peak)
        low_peak = max(low, low_peak * low / (low + amount))
        high_peak = max(high, high_peak * high / (high + amount))
    return _bp(upper - lower)


def _adjustments(rows, cash, splits):
    """Compare the reported adjusted return with two conventions on its own raw path."""
    if all(row.get("adjusted_close") is None for row in rows):
        return None
    raw = _closes(rows)
    adjusted = _closes([dict(date=r["date"], close=r.get("adjusted_close")) for r in rows])
    previous = rows[0]["date"]
    backward = reinvested = Fraction(0)
    exceptions = []
    regular_max = Fraction(0)
    for row in rows[1:]:
        day = row["date"]
        ratio = splits.get(day, 1)
        amount = cash.get(day, 0)
        prior = raw[previous]
        if ratio <= 0 or prior <= ratio * amount:
            raise ValueError("Invalid split or nonpositive discounted price")
        actual = adjusted[day] / adjusted[previous]
        gap = abs(actual - ratio * raw[day] / (prior - ratio * amount))
        backward = max(backward, gap)
        if gap > Fraction(1, 10000):
            exceptions.append(dict(date=day, backward_gap_bp=_bp(gap),
                                   adjusted_return_bp=_signed_bp(actual - 1),
                                   price_return_bp=_signed_bp(ratio * raw[day] / prior - 1),
                                   issuer_reinvested_return_bp=_signed_bp(ratio * (raw[day] + amount) / prior - 1),
                                   no_cash_gap_bp=_bp(abs(actual - ratio * raw[day] / prior))))
        else:
            regular_max = max(regular_max, gap)
        reinvested = max(reinvested, abs(actual - ratio * (raw[day] + amount) / prior))
        previous = day
    return dict(worst_backward_gap_bp=_bp(backward), worst_reinvested_gap_bp=_bp(reinvested),
                backward_exceptions_above_one_bp=exceptions, max_other_backward_gap_bp=_bp(regular_max))


def _cash_review(issuer, observed, closes):
    """Bound the effect of reported amounts on a common raw path, without netting offsets."""
    missing = sorted(issuer.keys() - observed.keys())
    different = []
    span = Fraction(1)
    for day, value in sorted(observed.items()):
        if day not in issuer or day not in closes or value <= 0:
            raise ValueError("Unexpected cash observation")
        if issuer[day] != value:
            low, high = sorted((issuer[day], value))
            close = Fraction(closes[day])
            span *= (close + high) / (close + low)
            different.append(day)
    return dict(compared=len(observed), missing_dates=missing, different_dates=different,
                shared_dates_relative_bound_bp=_bp(span - 1) if observed else None)


def _fund(days, primary, reference, issuer, vendor, staged, splits=None):
    left, right = _closes(primary), _closes(reference)
    splits = splits or {}
    if (issuer.keys() != vendor.keys() or staged.keys() - issuer.keys()
            or not splits.keys() <= set(days[1:])
            or any(v <= 0 for series in (issuer, vendor, staged, splits) for v in series.values())):
        raise ValueError("Review unexpected cash coverage before calculating price sensitivity")
    ratios = list(widths(days, left, right, issuer))
    gaps = [d for d in days if left[d] != right[d]]
    lasting = [d for d in gaps if d in (days[0], days[-1]) or issuer.get(d, 0)]
    # Isolate source precision on one common EODHD raw price path. Treat each
    # missing staged amount as a separate counterfactual, never as evidence of zero.
    cash_ratio = Fraction(1)
    omissions = {}
    effects = {}
    previous = dict(zip(days[1:], days[:-1], strict=True))
    for d, amount in issuer.items():
        if d not in staged:
            omissions[d] = _bp(amount / right[d])
            prior = previous[d]
            split = splits.get(d, 1)
            quote = split * ((left[d] + amount) / left[prior] - (right[d] + amount) / right[prior])
            omission = -split * amount / left[prior]
            effects[d] = dict(price_path_with_common_cash_bp=_signed_bp(quote),
                              omit_cash_on_primary_bp=_signed_bp(omission),
                              primary_without_cash_minus_reference_with_cash_bp=_signed_bp(quote + omission))
        cash_ratio *= (right[d] + vendor[d]) / (right[d] + amount)
    return ratios, dict(conditional_price_bounds=_summary(days, ratios), different_closes=len(gaps),
                        cash_comparison=dict(eodhd=_cash_review(issuer, vendor, right),
                                             staged=_cash_review(issuer, staged, right)),
                        single_fund_drawdown_change_bound_bp=_drawdown_width(days, left, right, issuer, splits),
                        terminal_sensitive_dates=lasting, issuer_ex_dates=len(issuer),
                        vendor_cash_only_relative_bp=_bp(max(cash_ratio, 1 / cash_ratio) - 1),
                        staged_missing_cash_if_omitted_bp=omissions, conditional_daily_effects=effects)


def _pair(home, key, manifest, days, issuer_hashes=()):
    files, staged, _, prices = _replay(home, key, manifest)
    if len(files) != 2 or not all(name.endswith(".zip") for name in files):
        raise ValueError("Expected exactly two price ZIPs")
    if issuer_hashes and set(issuer_hashes).intersection(set(staged["files"].values()) | member_hashes(files.items())):
        raise ValueError("Staged price data reused as issuer evidence")
    review = _inspect(files, sorted(SYMBOLS), date.fromisoformat(staged["through"]), {}, "unconfirmed")
    if review["issues"] or len(review["pairs"]) != 1:
        raise ValueError("Review the paired price inventory")
    for series in ("raw", "adj"):
        for symbol in SYMBOLS:
            if any((symbol,d) not in prices.get(series, {}) for d in days):
                raise ValueError(f"Missing paired {series} study sessions for {symbol}")
    return {symbol: [dict(date=d, close=prices["raw"][symbol,d]["close"],
                          adjusted_close=prices["adj"][symbol,d]["close"]) for d in days]
            for symbol in SYMBOLS}


def investigate(home, snapshot, reference, inventory, events, paired_inventory=None):
    report, values, _ = assemble(home, events, snapshot=snapshot, references=[reference],
                                 symbols=SYMBOLS, start=FIRST, through=LAST,
                                 profile="buy_and_hold", reference_splits=True)
    history = home / "history"
    manifest = json.loads(_blob(history / "snapshots", reference))
    vendor = json.loads(_blob(history / "objects", report["normalized"][reference]))
    files, staged, dividends, prices = _replay(home, inventory, manifest)
    kind, key, ledgers = _read_evidence(events, manifest)
    if kind != "issuer" or key != report["evidence"]["evidence.json"]:
        raise ValueError("Issuer evidence changed during comparison")
    _, days = _window(SYMBOLS, date.fromisoformat(FIRST), date.fromisoformat(LAST), staged["through"])
    paired = _pair(home, paired_inventory, manifest, days) if paired_inventory else None
    funds, paths = {}, []
    for symbol in SYMBOLS:
        primary = values["panel"][symbol]
        source = "snapshot"
        if paired:
            primary = paired[symbol]
            source = "staged_pair_diagnostic_only"
        elif symbol == "IEF" and not primary:
            fallback = _staged(files, staged, prices)
            primary = [dict(date=d, **fallback[d]) for d in days if d in fallback]
            source = "staged_IEF_diagnostic_only"
        ledger = ledgers[symbol]["dividends"]
        windows = report["funds"][symbol]["reference_action_windows"]
        if (ledger.first > days[1] or ledger.through < LAST or not dividends.get(symbol)
                or set(windows) != {"dividends", "splits"}
                or any(not span or span["first"] > days[1] or span["through"] < LAST
                       for span in windows.values())):
            raise ValueError(f"Missing action evidence for {symbol}")

        def window(amounts):
            return {d: Fraction(v) for d, v in amounts.items() if FIRST < d <= LAST}

        cash = window(ledger.rows)
        reported = window({r["date"]: r["amount"] for r in vendor[symbol]["dividends"]})
        splits = window({r["date"]: r["ratio"] for r in vendor[symbol]["splits"]})
        coverage = _split_coverage(days, splits, ledgers[symbol].get("splits"), symbol)
        ratios, summary = _fund(days, primary, values["reference"][symbol], cash, reported,
                                window(dividends[symbol]), splits)
        funds[symbol] = dict(summary, **coverage, raw_source=source, provisional_cash=ledger.provisional(days[1], LAST),
                             assumed_eodhd_splits={d: str(r) for d, r in splits.items()},
                             eodhd_adjustments=_adjustments(values["reference"][symbol], cash, splits),
                             marilux_adjustments=_adjustments(primary, cash, splits))
        paths.append(ratios)
    check_current(home, report)
    return dict(schema=5, status="DIAGNOSTIC_ONLY", research_authorized=False,
                paired_inventory_status="UNQUALIFIED" if paired_inventory else None,
                paired_inventory=paired_inventory, qualification_applies_to_snapshot_only=True,
                assumptions="Common splits, issuer ex-date cash reinvested, each raw close from either feed",
                inputs=report["inputs"], inventory=inventory, issuer=key, sessions=len(days),
                qualification_sha256=digest(json_bytes(report)), qualification_status=report["status"],
                blockers=report["blockers"], funds=funds,
                long_only_hold_bound=_summary(days, [max(v) for v in zip(*paths, strict=True)]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home() / ".quantlab")
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--reference", required=True)
    parser.add_argument("--inventory", required=True)
    parser.add_argument("--paired-inventory", help="Inspect both ZIPs without changing snapshot qualification")
    parser.add_argument("--events", type=Path, required=True)
    result = investigate(**vars(parser.parse_args()))
    sys.stdout.buffer.write(json_bytes(result))
    sys.exit(2 if result["paired_inventory"] or result["qualification_status"] != "PASS" else 0)
