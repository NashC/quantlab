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
from quantlab.close_uncertainty import _bp, _pair, _summary
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_compare import _window
from quantlab.history_events import _read_evidence
from quantlab.history_inventory import check_staged_sources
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
    valid = set(days)
    for left, right, cash, splits in funds.values():
        if (left.keys() != valid or right.keys() != valid
                or (cash.keys() | splits.keys()) - (valid - {days[0]})
                or any(r <= 0 for r in splits.values()) or any(v < 0 for v in cash.values())
                or any(v <= 0 for quotes in (left, right) for v in quotes.values())):
            raise ValueError("Require complete positive prices and valid in-window actions")

    # With identical targets, the net mark is monotone and homogeneous in
    # pretrade sleeve values. Bound the ratio by the worst sleeve for each
    # period, but require any two adjoining periods to share the reset quote.
    def opening(left, right):
        a, b = sorted((left[days[0]], right[days[0]]))
        return Fraction(b) / a

    local = {k: opening(x, y) for k, (x, y, _, _) in funds.items()}
    carried = local.copy()
    scale = 10**12
    marks = [Fraction(1)]
    previous = Fraction(1)
    turnover = Fraction(0)
    rate = Fraction(fee_bps, 10000)
    squared = 0
    for i, (prev, day) in enumerate(pairwise(days), 1):
        ends, starts, reinvest = {}, {}, {}
        growth = ratio = Fraction(0)
        for k, (left, right, cash, splits) in funds.items():
            low, high = sorted((Fraction(left[day]), Fraction(right[day])))
            amount = Fraction(cash.get(day, 0))
            end = (high + amount) / (low + amount)
            starts[k] = high / low
            reinvest[k] = starts[k] / end
            ends[k] = carried[k] * end
            ratio = max(ratio, local[k] * end)
            growth = max(growth, Fraction(splits.get(day, 1)) * (high + amount) / min(left[prev], right[prev]))
        marks.append(max(ends.values()))
        delta = growth * (1 - 1 / (ratio * previous))
        squared += (-(-delta * scale // 1)) ** 2
        previous = ratio
        if i in reset_set:
            # Normalizing component ratios in [1/R, R] gives an L1 weight
            # difference of at most 2(R-1)/(R+1). Fees amplify it by 1/(1-c).
            if len(funds) > 1:
                turnover += min(2 / (1 + rate), 2 * (ratio - 1) / ((ratio + 1) * (1 - rate)))
            # If k bounds both periods, the boundary contributes only
            # (1 + cash/low)/(1 + cash/high). Switching from j to k lets
            # distinct ETF quotes attain their worst cases independently.
            carried = {k: max(carried[k] * reinvest[k] if j == k else ends[j] * starts[k]
                              for j in funds) for k in funds}
            local = starts
            previous = Fraction(1)
        else:
            for k in funds:
                carried[k] *= reinvest[k]
                local[k] *= reinvest[k]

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
    check_staged_sources(home, ledgers, paired_inventory)
    funds = {}
    for symbol in SYMBOLS:
        panel = panels[symbol]
        cash = {d: Fraction(v) for d, v in ledgers[symbol]["dividends"].rows.items() if FIRST < d <= LAST}
        splits = {r["date"]: Fraction(r["ratio"]) for r in panel["splits"]}
        funds[symbol] = _closes(paired[symbol]), _closes(panel["bars"]), cash, splits
    return dict(schema=2, status="DIAGNOSTIC_ONLY", research_authorized=False, historical_decision=None,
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
