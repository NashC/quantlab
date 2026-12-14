"""Test staged Marilux adjustments against issuer cash without altering either delivery."""

import argparse
import os
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from quantlab.action_accounting import _number
from quantlab.close_uncertainty import _pair
from quantlab.codec import json_bytes
from quantlab.history_compare import _window
from quantlab.history_events import _KNOWN_SPLITS, _read_evidence
from quantlab.history_inventory import _replay, check_staged_sources
from quantlab.treasury_actions import _END, _FUNDS, _HALF, _START, _invert, _rebuild, _split_coverage


def _ratio_screen(quotes, cash, splits):
    """Infer daily new-per-old intervals using only adjacent quotes and fixed cash."""
    outside = []
    ordinary = []
    for (_, p, a), (day, q, b) in pairwise(quotes):
        # Invert 1/r = (pre factor / post factor) + post-event cash / prior raw.
        amount = cash.get(day, 0)
        low = p / ((a + _HALF) * q / (b - _HALF) + amount)
        high = p / ((a - _HALF) * q / (b + _HALF) + amount)
        if not low <= splits.get(day, 1) <= high:
            outside.append(day)
        if day not in splits:
            ordinary.append((low, high))
    return dict(intervals=len(quotes) - 1, incompatible_sessions=outside,
                assumed_unsplit_sessions=len(ordinary),
                smallest_lower_ratio=_number(min(a for a, _ in ordinary)) if ordinary else None,
                largest_upper_ratio=_number(max(b for _, b in ordinary)) if ordinary else None)


def _compare(days, bars, issuer, staged, splits):
    if (len(days) < 2 or sorted(set(days)) != days or [bar["date"] for bar in bars] != days
            or not issuer or not staged or not staged.keys() <= issuer.keys()
            or not (issuer.keys() | splits.keys()) <= set(days[1:])
            or any(v <= 0 for series in (issuer, staged, splits) for v in series.values())):
        raise ValueError("Review session keys, missing evidence, extra dates or nonpositive terms")
    quotes = [(r["date"], Fraction(r["close"]), Fraction(r["adjusted_close"])) for r in bars]
    missing = sorted(issuer.keys() - staged.keys())
    # A missing row supplies no discount in this model. Never report zero as an observed payment.
    scenarios = dict(issuer=issuer, staged_omitting_absent=staged)
    result = _invert(quotes, splits, scenarios)
    events = result["events"]
    reconstruction = {k: _rebuild(quotes, splits, amounts) for k, amounts in scenarios.items()}
    # Keep observed amounts separate from the scenario that applies zero
    # discount when an entry is missing. Classify using exact fractions.
    findings = {}
    for day in sorted(issuer):
        if staged.get(day) == issuer[day]:
            continue
        event = events[day]
        compatible = event.get("compatible", {})
        supports_omission = (
            day in missing and day not in splits and event.get("no_action_compatible") is True
            and compatible.get("issuer") is False and not result["inconsistent_blocks"]
            and reconstruction["staged_omitting_absent"]["outside"] == 0)
        findings[day] = dict(issuer=_number(issuer[day]),
                             staged=_number(staged[day]) if day in staged else None,
                             issuer_compatible=compatible.get("issuer"),
                             staged_compatible=compatible.get("staged_omitting_absent") if day in staged else None,
                             supports_omitted_adjustment=supports_omission)
    return dict(sessions=len(days), issuer_ex_dates=len(issuer), staged_ex_dates=len(staged),
                staged_missing=missing, conditional_splits={d: str(v) for d, v in splits.items()},
                reconstruction=reconstruction, cash_findings=findings,
                unchanged_factor_possible=[d for d, r in events.items() if r.get("no_action_compatible")],
                issuer_cash_excluded=[d for d, r in events.items()
                                      if d in issuer and r.get("compatible", {}).get("issuer") is False],
                ratio_screen_with_issuer_cash=_ratio_screen(quotes, issuer, splits), **result)


def investigate(home, paired_inventory, dividend_inventory, issuer):
    cutoff = {"provider": "Marilux", "through": _END.isoformat()}
    _, days = _window(_FUNDS, _START, _END, cutoff["through"])
    pairs = _pair(home, paired_inventory, cutoff, days)
    _, _, dividends, _ = _replay(home, dividend_inventory, cutoff)
    source, key, ledgers = _read_evidence(issuer, cutoff)
    if source != "issuer":
        raise ValueError("Expected issuer evidence")

    check_staged_sources(home, ledgers, paired_inventory, dividend_inventory)

    def window(rows):
        return {d: Fraction(v) for d, v in rows.items() if days[0] < d <= days[-1]}

    funds = {}
    for symbol in _FUNDS:
        ledger = ledgers.get(symbol, {}).get("dividends")
        if (not ledger or ledger.first > days[1] or ledger.through < days[-1]
                or ledger.provisional(days[1], days[-1])):
            raise ValueError(f"Require reviewed issuer dividend coverage for {symbol}")
        splits = window(_KNOWN_SPLITS.get(symbol, {}))
        coverage = _split_coverage(days, splits, ledgers[symbol].get("splits"), symbol)
        result = _compare(days, pairs[symbol], window(ledger.rows), window(dividends.get(symbol, {})), splits)
        funds[symbol] = dict(**coverage, **result)
    return dict(schema=2, purpose="staged_adjustment_review", status="REVIEW", research_authorized=False,
                paired_inventory=paired_inventory, dividend_inventory=dividend_inventory, issuer_sha256=key,
                start=days[0], through=days[-1], adjusted_half_step_usd=_number(_HALF),
                payment_dates_verified=False, funds=funds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--paired-inventory", required=True)
    parser.add_argument("--dividend-inventory", required=True)
    parser.add_argument("--issuer", type=Path, required=True)
    print(json_bytes(investigate(**vars(parser.parse_args()))).decode(), end="")
    raise SystemExit(2)
