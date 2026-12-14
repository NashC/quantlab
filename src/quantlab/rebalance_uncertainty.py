"""Conditional price sensitivity bounds for fixed schedules. Never score a portfolio."""

import argparse
import json
import os
from datetime import date
from fractions import Fraction
from itertools import pairwise
from math import isqrt
from pathlib import Path

from quantlab import treasury_actions
from quantlab.close_uncertainty import _bp, _pair, _summary, widths
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_compare import _window
from quantlab.history_events import _read_evidence
from quantlab.portfolio import Rebalance, _period
from quantlab.research_policy import _closes
from quantlab.study_registration import FIRST, LAST, SYMBOLS


def _bounds(days, funds, frequency, fee_bps):
    """Each sleeve contains two positive raw paths, ex-date cash and split factors."""
    if (not funds or len(days) < 3 or list(days) != sorted(set(days))
            or not isinstance(frequency, Rebalance)
            or type(fee_bps) is not int or not 0 <= fee_bps <= 100):
        raise ValueError("Require an ordered panel, calendar schedule and integral fee of 0 to 100 bp")
    periods = [_period(date.fromisoformat(d), frequency) for d in days]
    resets = [i for i in range(1, len(days)) if periods[i] != periods[i-1]]
    reset_set = set(resets)
    # Segment endpoints overlap. On a reset date the old position earns the
    # cash. The new position starts at that same close with no extra payment.
    stops = [0, *resets]
    if stops[-1] != len(days) - 1:
        stops.append(len(days) - 1)
    valid = set(days[1:])
    growth = [Fraction(0)] * len(days)
    local = [Fraction(1)] * len(days)
    for left, right, cash, splits in funds.values():
        if (left.keys() != set(days) or right.keys() != left.keys()
                or (cash.keys() | splits.keys()) - valid or any(r <= 0 for r in splits.values())):
            raise ValueError("Require complete sessions and in-window actions with positive split terms")
        for start, end in pairwise(stops):
            segment = days[start:end + 1]
            path = widths(segment, {d: left[d] for d in segment}, {d: right[d] for d in segment},
                          {d: cash[d] for d in segment[1:] if d in cash})
            for i, ratio in enumerate(path, start):
                local[i] = max(local[i], ratio)
        for i, (prev, day) in enumerate(pairwise(days), 1):
            high = max(left[day], right[day]) + cash.get(day, 0)
            growth[i] = max(growth[i], Fraction(splits.get(day, 1)) * high / min(left[prev], right[prev]))

    # A proportional-cost reset is monotone and homogeneous in pretrade
    # holdings. The worst sleeve ratio still bounds the net mark.
    scale = 10**12
    marks = [Fraction(1)]
    previous = carried = Fraction(1)
    turnover = Fraction(0)
    rate = Fraction(fee_bps, 10000)
    squared = 0
    for i, ratio in enumerate(local[1:], 1):
        marks.append(carried * ratio)
        # The carried factor cancels inside each one-period return.
        delta = growth[i] * (1 - 1 / (ratio * previous))
        squared += (-(-delta * scale // 1)) ** 2
        previous = ratio
        if i in reset_set:
            # L1 distance between normalized weights <= min(2, ratio**2 - 1).
            turnover += min(2 / (1 + rate), (ratio**2 - 1) / (1 - rate))
            carried = marks[-1]
            previous = Fraction(1)

    # Centering cannot increase the Euclidean norm of return differences.
    # Compute ceil(sqrt(252 * squared / (n - 1))) with integer arithmetic.
    vol = 1 + isqrt((252 * squared - 1) // (len(days) - 2)) if squared else 0
    return dict(**_summary(days, marks), resets=len(resets), fee_per_leg_bp=fee_bps,
                annualized_volatility_change_bound_bp=_bp(Fraction(vol, scale)),
                cumulative_turnover_change_bound_bp=_bp(turnover),
                sum_of_fee_fractions_change_bound_bp=_bp(rate * turnover))


def _monthly_overlap(days, funds):
    """Isolate quotes used both to reinvest cash and to reset positions.

    The question is how much *other* price uncertainty could remain if both
    paths used the same quote on those dates. No source is judged correct.
    """
    resets = {b for a, b in pairwise(days) if a[:7] != b[:7]}
    aligned, disputed = {}, {}
    for symbol, (left, right, cash, splits) in funds.items():
        overlap = sorted(d for d in cash.keys() & resets if left[d] != right[d])
        if overlap:
            disputed[symbol] = overlap
        # Equal quotes cancel in both the terminal mark and the reinvestment
        # ratio. Do not reuse this counterfactual for daily risk metrics.
        aligned[symbol] = left, {**right, **{d: left[d] for d in overlap}}, cash, splits
    result = _bounds(days, aligned, Rebalance.MONTHLY, 5)
    return dict(shared_quote_assumption=disputed, terminal_relative_bp=result["terminal_relative_bp"])


def investigate(home, eodhd_snapshot, paired_inventory, issuer):
    actions = treasury_actions.investigate(home, eodhd_snapshot, issuer)
    archive = home / "history"
    manifest = json.loads(_blob(archive / "snapshots", eodhd_snapshot))
    panels = json.loads(_blob(archive / "objects", manifest["normalized_sha256"]))
    kind, key, ledgers = _read_evidence(issuer, manifest)
    if kind != "issuer" or key != actions["issuer_sha256"]:
        raise ValueError("Issuer evidence changed during review")
    _, days = _window(SYMBOLS, date.fromisoformat(FIRST), date.fromisoformat(LAST), manifest["through"])
    paired = _pair(home, paired_inventory, manifest, days)
    funds = {}
    for symbol in SYMBOLS:
        panel = panels[symbol]
        cash = {d: Fraction(v) for d, v in ledgers[symbol]["dividends"].rows.items() if FIRST < d <= LAST}
        splits = {r["date"]: Fraction(r["ratio"]) for r in panel["splits"]}
        funds[symbol] = _closes(paired[symbol]), _closes(panel["bars"]), cash, splits
    return dict(schema=1, status="DIAGNOSTIC_ONLY", research_authorized=False, historical_decision=None,
                eodhd_snapshot=eodhd_snapshot, paired_inventory=paired_inventory, paired_status="UNQUALIFIED",
                symbols=list(SYMBOLS), start=FIRST, through=LAST, sessions=len(days),
                issuer_sha256=key, action_review_sha256=digest(json_bytes(actions)),
                capture_issues=actions["capture_issues"],
                assumptions="Long only, fixed targets, issuer ex-date reinvestment, EODHD split scenario",
                monthly_shared_ex_date_resets=_monthly_overlap(days, funds),
                bounds={f.value: [_bounds(days, funds, f, bp) for bp in (5, 15)] for f in Rebalance})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--eodhd-snapshot", required=True)
    parser.add_argument("--paired-inventory", required=True)
    parser.add_argument("--issuer", type=Path, required=True)
    print(json_bytes(investigate(**vars(parser.parse_args()))).decode(), end="")
    raise SystemExit(2)
