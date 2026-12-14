"""Reconstruct quoted ETF adjustments from a single EODHD pilot and reviewed issuer cash."""

import argparse
import os
from datetime import date
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from quantlab.action_accounting import _dates, _number, _timing
from quantlab.action_review import _documents
from quantlab.codec import json_bytes
from quantlab.history import _blob, verify
from quantlab.history_compare import _window
from quantlab.history_coverage import _gaps
from quantlab.history_events import _KNOWN_SPLITS, _read_evidence
from quantlab.history_sources import _json, _number as _positive

_FUNDS = ("SPY", "IEF", "BIL")
_START, _END = date(2007, 5, 30), date(2026, 12, 11)
_HALF = Fraction(1, 20_000)  # Four-decimal adjusted quote scenario, inclusive ties.


def _restore(rows, splits):
    """Undo only later splits. Ex-date cash already uses that day's new share."""
    scale = Fraction(1)
    restored = {}
    for day in sorted(rows.keys() | splits.keys(), reverse=True):
        if day in rows:
            restored[day] = Fraction(_positive(rows[day]["value"])) * scale
        scale *= splits.get(day, 1)
    return restored


def _rebuild(quotes, splits, cash):
    """Hold the terminal raw close fixed. Never re-anchor to intermediate observations."""
    factor = Fraction(1)
    gaps = []
    largest = Fraction(0)
    for i in reversed(range(len(quotes))):
        day, close, adjusted = quotes[i]
        gap = abs(factor * close - adjusted)
        largest = max(largest, gap)
        if gap > _HALF:
            gaps.append(day)
        if i and (day in splits or day in cash):
            prior = quotes[i - 1][1]
            factor *= 1 / splits.get(day, Fraction(1)) - cash.get(day, Fraction(0)) / prior
            if factor <= 0:
                raise ValueError(f"Nonpositive prior close after split and discount on {day}")
    return dict(outside=len(gaps), first_outside=gaps[-1] if gaps else None,
                last_outside=gaps[0] if gaps else None, largest_abs_gap_usd=_number(largest))


def _invert(quotes, splits, scenarios):
    """Bound each action using every observation between adjacent declared events."""
    boundaries = splits.keys() | scenarios["issuer"].keys()
    blocks = []
    for day, close, adjusted in quotes:
        if adjusted <= _HALF or close <= 0 or (adjusted * 10_000).denominator != 1:
            raise ValueError(f"Expected positive raw and four-place adjusted quotes on {day}")
        low, high = (adjusted - _HALF) / close, (adjusted + _HALF) / close
        if blocks and day not in boundaries:
            first, _, _, left, right = blocks.pop()
            low, high = max(left, low), min(right, high)
        else:
            first = day
        blocks.append((first, day, close, low, high))
    broken = [dict(first=a, last=b) for a, b, _, low, high in blocks if low > high]
    events = {}
    for (_, _, p, left, right), (day, _, _, low, high) in pairwise(blocks):
        ratio = splits.get(day, Fraction(1))
        if left > right or low > high:
            events[day] = dict(status="INCONSISTENT_ADJACENT_BLOCK")
            continue
        # pre_factor / post_factor = 1 / ratio - cash / prior_close.
        lower = p / ratio - p * right / low
        upper = p / ratio - p * left / high
        terms = {name: path.get(day, Fraction(0)) for name, path in scenarios.items()}
        events[day] = dict(status="BOUNDED", new_per_old=str(ratio),
                           cash_low=_number(lower), cash_high=_number(upper),
                           cash={k: _number(v) for k, v in terms.items()},
                           compatible={k: lower <= v <= upper for k, v in terms.items()},
                           zero_cash_compatible=lower <= 0 <= upper,
                           no_action_compatible=max(left, low) <= min(right, high))
    return dict(blocks=len(blocks), inconsistent_blocks=broken, events=events)


def _compare(sessions, panel, rows, issuer, payments):
    if panel["actions"] != "EODHD reported" or [b["date"] for b in panel["bars"]] != sessions:
        raise ValueError("Expected a complete three-endpoint study window with every XNYS session")
    quotes = [(r["date"], Fraction(r["close"]), Fraction(r["adjusted_close"])) for r in panel["bars"]]
    splits = {r["date"]: Fraction(r["ratio"]) for r in panel["splits"]}
    raw = {r["date"]: Fraction(r["amount"]) for r in panel["dividends"]}
    if (not issuer or raw.keys() != rows.keys() or raw.keys() != issuer.keys()
            or (raw.keys() | splits.keys()) - set(sessions[1:])):
        raise ValueError("Reconcile missing or out-of-window events before comparing cash conventions")
    restored = _restore(rows, splits)
    scenarios = dict(issuer=issuer, unadjusted_value=raw, restored_value=restored)
    paid, issues = _timing(issuer, payments, {d: r.get("paymentDate") for d, r in rows.items()})
    return dict(sessions=len(sessions), distributions=len(raw),
                cash_field_differences=sorted(d for d in raw if raw[d] != restored[d]),
                payable_dates_matched=len(paid), payment_issues=issues,
                reconstruction={k: _rebuild(quotes, splits, cash) for k, cash in scenarios.items()},
                **_invert(quotes, splits, scenarios))


def _split_coverage(sessions, splits, evidence, symbol):
    """Account for the issuer's actual period, including sessions without an event."""
    expected = [date.fromisoformat(day) for day in sessions[1:]]
    covered = set()
    for day in sessions[1:]:
        if evidence and evidence.first <= day <= evidence.through:
            if Fraction(evidence.rows.get(day, "1")) != splits.get(day, 1):
                raise ValueError(f"Conflicting issuer split for {symbol} on {day}")
            if not evidence.provisional(day, day):
                covered.add(date.fromisoformat(day))
    return dict(issuer_split_sessions=len(covered), issuer_split_gaps=_gaps(expected, covered))


def investigate(home, eodhd_snapshot, issuer):
    manifest = verify(home, eodhd_snapshot, current=True)
    if manifest["provider"] != "EODHD" or len(manifest["sources"]) != 1:
        raise ValueError("Supply a single EODHD pilot capture")
    _, sessions = _window(_FUNDS, _START, _END, manifest["through"])
    source, key, ledgers = _read_evidence(issuer, manifest)
    if source != "issuer":
        raise ValueError("Expected independent issuer evidence")
    documents = _documents(issuer, source, key)
    root = home / "history" / "objects"
    panels = _json(_blob(root, manifest["normalized_sha256"]))
    links = manifest["sources"][0]["files"]
    receipt = _json(_blob(root, links["receipt.json"]))
    cache, funds = {}, {}
    for symbol in _FUNDS:
        cash = ledgers.get(symbol, {}).get("dividends")
        if not cash or cash.first > sessions[1] or cash.through < sessions[-1]:
            raise ValueError(f"Missing issuer distribution coverage for {symbol}")
        if cash.provisional(sessions[1], sessions[-1]):
            raise ValueError(f"Review provisional {symbol} cash before comparing amounts")
        for kind in ("eod", "div", "splits"):
            meta = receipt["files"].get(f"{symbol}-{kind}.json")
            if not meta or meta["first"] != sessions[0] or meta["through"] != sessions[-1]:
                raise ValueError(f"Require matching study dates for all three {symbol} endpoints")
        panel = panels[symbol]
        splits = {r["date"]: Fraction(r["ratio"]) for r in panel["splits"]}
        if splits != _KNOWN_SPLITS.get(symbol, {}):
            raise ValueError(f"Review unexpected {symbol} split history before applying the pilot scenario")
        evidence = ledgers[symbol].get("splits")
        coverage = _split_coverage(sessions, splits, evidence, symbol)
        raw = _json(_blob(root, links[f"{symbol}-div.json"]))
        amounts = {d: Fraction(v) for d, v in cash.rows.items() if sessions[0] < d <= sessions[-1]}
        result = _compare(sessions, panel, {r["date"]: r for r in raw}, amounts,
                          _dates(documents, symbol, cache))
        details = manifest["funds"][symbol]
        funds[symbol] = dict(capture_status=details["status"], flags=details["validation"]["flags"],
                             **coverage, **result)
    return dict(schema=1, purpose="treasury_adjustment_diagnostic", status="REVIEW",
                research_authorized=False, start=_START, through=_END,
                eodhd_snapshot=eodhd_snapshot, issuer_sha256=key, capture_issues=manifest["issues"],
                split_basis="conditional_on_provider", adjusted_half_step_usd=_number(_HALF), funds=funds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--eodhd-snapshot", required=True)
    parser.add_argument("--issuer", type=Path, required=True)
    report = investigate(**vars(parser.parse_args()))
    print(json_bytes(report).decode(), end="")
    raise SystemExit(2)  # Diagnostic only, even when the model reproduces every quote.


if __name__ == "__main__":
    main()
