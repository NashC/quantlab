"""Follow up discrepancies in the pinned 2026 comparison across overlapping captures."""
from decimal import Decimal as D, ROUND_HALF_UP, localcontext

import quality as q


def findings(symbol, reference, bars, dividends, split, ends):
    """Keep original escalation thresholds. Precision labels are descriptive only."""
    primary = reference["bars"][symbol]
    expected = reference["cash"][symbol]
    with localcontext(prec=80):
        cross = q.compare(primary, bars, ends, spy=symbol == "SPY", volume_ok=not split)
        common = primary.keys() & bars.keys()
        observations = {}
        if not split:
            for day in sorted(common):
                a, z = primary[day][4], bars[day][4]
                gap = z - a
                observations["volume", day] = dict(
                    primary=a, secondary=z, gap=gap, percent=100 * gap / a,
                    flag=day in cross["volume_over_1pct"], large=abs(gap) > 100,
                    rounding=abs(gap) <= D(".5"))
        events = expected.keys() | dividends.keys() if reference.get("complete_cash", True) else expected.keys()
        previous = dict(zip(sorted(common)[1:], sorted(common)))
        for day in sorted(common & events):
            a, z = expected.get(day), dividends.get(day)
            gap = z - a if a is not None and z is not None else None
            # Isolate the effect of using either amount on the same prior close.
            bp = None
            if gap is not None and not split and day in previous:
                bp = gap * 10000 / primary[previous[day]][3]
            observations["cash", day] = dict(cash_gap_bp=bp,
                primary=a, secondary=z, gap=gap, percent=None, large=False,
                flag=gap is None or abs(gap) > D(".000001"),
                rounding=gap is not None and a.quantize(D(".00001"), rounding=ROUND_HALF_UP) == z)
    return cross, observations


def follow(captures, reference, ends):
    """Input is chronological, in whole vintages. An expired session never clears a flag."""
    if not captures:
        raise ValueError("No completed capture")
    watch, comparison = {}, {}
    for capture, symbols in captures:
        comparison = {}
        for symbol, (bars, cash, split) in symbols.items():
            cross, observations = findings(symbol, reference, bars, cash, split, ends)
            comparison[symbol] = dict(
                sessions=cross["sessions"], through=cross["last"], closes=len(cross["raw_differences"]["close"]),
                returns=cross["returns_checked"], return_gaps=len(cross["return_over_1bp"]),
                decisions=cross["targets_checked"], changed=len(cross["changed_targets"]),
                windows=cross["liquidity_windows"], screens=len(cross["changed_liquidity_screen"]),
                split=split, cash=sum(kind == "cash" and item["gap"] is not None
                                      for (kind, day), item in observations.items()),
                precision_matches=sum(kind == "cash" and item["rounding"]
                                      for (kind, day), item in observations.items()))
            for (field, day), row in observations.items():
                key = (symbol, field, day)
                if row["flag"] or row["large"] or key in watch:
                    item = watch.setdefault(key, dict(symbol=symbol, field=field, day=day,
                                            first=capture, original=row["secondary"], samples=0, revisions=0))
                    if item["samples"] and item["secondary"] != row["secondary"]:
                        item["revisions"] += 1
                    item.update(row, last=capture, samples=item["samples"] + 1, status=(
                        "missing event" if row["gap"] is None else
                        "review" if row["flag"] else "within threshold"))
            for (ticker, field, day), item in watch.items():
                if ticker != symbol or (field, day) in observations:
                    continue
                if (field == "cash" and day in bars and day in reference["bars"][symbol]
                        and reference.get("complete_cash", True)):
                    # An extra payment has gone away. The session is still in
                    # scope and neither feed now has a payment. Keep the trail.
                    item["revisions"] += int(item["secondary"] is not None)
                    item.update(secondary=None, gap=None, cash_gap_bp=None, flag=False, rounding=False,
                                last=capture, samples=item["samples"] + 1, status="withdrawn")
                else:
                    item["status"] = "split review" if split and field == "volume" else "outside coverage"
    return dict(latest=capture, comparison=comparison, events=[watch[k] for k in sorted(watch)])
