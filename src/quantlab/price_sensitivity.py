"""Offline bounds on buy-and-hold sensitivity to a change of adjusted-price source."""

import argparse
import json
import os
from datetime import date
from fractions import Fraction
from math import ceil
from pathlib import Path

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_compare import compare_snapshots
from quantlab.return_reconstruction import _bp


def _upper(value):
    """Round a nonnegative absolute bound outwards to a millionth of a bp."""
    units = ceil(value * 10_000 * 10**6)
    return f"{units // 10**6}.{units % 10**6:06d}"


def _bounds(days, pairs):
    # For fixed nonnegative opening weights, the ratio of the two account
    # values is a weighted average of ETF ratios, using reference closing
    # weights. This continues to hold as those weights drift.
    low = high = terminal = largest = None
    gaps = {day: [] for day in days}
    for symbol, (left, right) in sorted(pairs.items()):
        a, b = left[days[0]], right[days[0]]
        for day in days:
            x, y = left[day] / a, right[day] / b
            ratio = x / y
            gaps[day].append((x-y, symbol))
            if low is None or ratio < low[0]:
                low = ratio, symbol, day
            if high is None or ratio > high[0]:
                high = ratio, symbol, day
            if largest is None or abs(x-y) > abs(largest[0]):
                largest = x-y, symbol, day
        if terminal is None or abs(x-y) > abs(terminal[0]):
            terminal = x-y, symbol, day

    def point(item):
        gap, fund, day = item
        return dict(symbol=fund, date=day, signed_gap_bp=_bp(gap), absolute_bound_bp=_upper(abs(gap)),
                    over_one_bp=abs(gap)*10_000 > 1)

    # Any change in a difference of two portfolio returns is a difference
    # between convex combinations of these same-date signed ETF gaps.
    def spread(day):
        lo, small = min(gaps[day])
        hi, large = max(gaps[day])
        return hi-lo, small, large

    def spread_point(day):
        width, small, large = spread(day)
        return dict(date=day, absolute_bound_bp=_upper(width), over_one_bp=width*10_000 > 1,
                    low_symbol=small, high_symbol=large if width else small)

    worst = max(days, key=lambda day: spread(day)[0])
    # A drawdown uses two closes. The smaller trough/peak wealth multiple
    # is at least low/high times the larger one, even with different peaks.
    distortion = 1 - low[0] / high[0]
    return dict(terminal=point(terminal), worst_close=point(largest),
                return_gap=dict(terminal=spread_point(days[-1]), worst_close=spread_point(worst)),
                drawdown_bound_bp=_upper(distortion), drawdown_bound_over_one_bp=distortion*10_000 > 1,
                ratio_extremes=[dict(symbol=sym, date=day, relative_gap_bp=_bp(value-1))
                                for value, sym, day in (low, high)])


def sensitivity(home, candidate, reference, *, start, through, symbols=("SPY", "IEF", "BIL")):
    """Preserve comparison warnings. Never bridge gaps or release a dataset."""
    audit = compare_snapshots(home, candidate, reference, symbols=symbols, start=start, through=through)
    calendar = xnys(start, through)
    days = [d.date().isoformat() for d in calendar.sessions_in_range(start, through)]
    panels = [json.loads(_blob(home / "history" / "objects", audit[side]["normalized_sha256"]))
              for side in ("candidate", "reference")]
    pairs, funds = {}, {}
    for symbol, check in audit["funds"].items():
        complete = not any(side["missing"] or side["unexpected"] for side in check["coverage"].values())
        bounds = None
        if complete:
            pair = tuple({r["date"]: Fraction(r["adjusted_close"]) for r in panel[symbol]["bars"]
                          if days[0] <= r["date"] <= days[-1]} for panel in panels)
            pairs[symbol] = pair
            bounds = _bounds(days, {symbol: pair})
        funds[symbol] = dict(coverage=check["coverage"], possible_reimport=check["possible_reimport"],
                             comparison_status=check["status"], fields=check["fields"],
                             volume_basis=check["volume_basis"], bounds=bounds)
    missing = sorted(funds.keys()-pairs.keys())
    joint = None if missing else _bounds(days, pairs)
    attention = []
    if joint:
        if joint["worst_close"]["over_one_bp"]:
            attention.append("wealth")
        if joint["return_gap"]["worst_close"]["over_one_bp"]:
            attention.append("return_gap")
        if joint["drawdown_bound_over_one_bp"]:
            attention.append("drawdown_bound")
    return dict(schema=2, purpose="price_sensitivity_only", research_authorized=False,
                comparison_sha256=digest(json_bytes(audit)), comparison_status=audit["status"],
                comparison=audit["comparison"], candidate=audit["candidate"], reference=audit["reference"],
                start=days[0], through=days[-1], expected_sessions=len(days), funds=funds,
                unavailable_funds=missing, joint_bounds=joint,
                joint_bounds_over_one_bp=attention if joint else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--reference", required=True)
    parser.add_argument("--symbols", nargs="+", default=["SPY", "IEF", "BIL"])
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    result = sensitivity(**vars(parser.parse_args()))
    print(json_bytes(result).decode(), end="")
    if result["unavailable_funds"] or result["comparison_status"] != "AGREE" or result["joint_bounds_over_one_bp"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
