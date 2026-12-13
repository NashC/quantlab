"""Scope-specific raw-close and reinvestment checks. A pass grants no authority."""

from decimal import Context, localcontext
from fractions import Fraction

from quantlab.codec import digest, json_bytes
from quantlab.history_validation import _series
from quantlab.price_impact import _volatility
from quantlab.research_actions import decimal_text, growth
from quantlab.research_engine import validate_rows

# These are prospective engineering limits, not fitted to provider differences.
_LIMITS_BP = {"buy_and_hold": "1", "periodic": "0.5"}


def _closes(rows):
    if not isinstance(rows, (tuple, list)) or len(rows) < 2:
        raise ValueError("Need at least two sessions on both feeds")
    data = [dict(date=row["date"], close=row["close"]) for row in rows]
    return {day.isoformat(): Fraction(close) for day, (close,) in _series(data, "close")}


def _aligned(rows, other):
    left, right = _closes(rows), _closes(other)
    if left.keys() != right.keys():
        raise ValueError("Candidate and reference sessions differ")
    return left, right


def _path(rows, closes):
    """Apply identical ex-date terms to each raw path, including simultaneous actions."""
    previous = None
    level = Fraction(1)
    for row in rows:
        day = row["date"]
        close = closes[day]
        change = None
        if previous is not None:
            factor = growth(previous, close, row["cash"], row["split"])
            level *= factor
            change = factor - 1
        yield day, change, level
        previous = close


def reference_panel(panel, reference):
    """Construct a sensitivity input from a previously checked, aligned reference."""
    if not panel or panel.keys() != reference.keys():
        raise ValueError("Expected identical, nonempty instrument sets")
    result = {}
    sessions = None
    for symbol, rows in sorted(panel.items()):
        validate_rows(rows)
        other = reference[symbol]
        _, prices = _aligned(rows, other)
        if sessions is not None and sessions != prices.keys():
            raise ValueError("Different study windows across instruments")
        sessions = prices.keys()
        result[symbol] = [
            dict(date=day, close=bar["close"], adjusted_close=bar.get("adjusted_close"),
                 cash=row["cash"], split=row["split"], total_index=decimal_text(level),
                 total_return=decimal_text(change) if change is not None else None)
            for row, bar, (day, change, level) in zip(rows, other, _path(rows, prices), strict=True)
        ]
    return result


def _gap(value, limit):
    return dict(gap_bp=decimal_text(value * 10000), exceeded=abs(value) > limit)


def _worst(values, limit):
    day, value = max(values, key=lambda pair: abs(pair[1]))
    return dict(date=day if value else None, **_gap(value, limit))


def _raw(rows, other, left, right, limit):
    # Keep shared-date diagnostics even if a missing close prevents path analysis.
    by_day = {r["date"]: r["close"] for r in other}
    overlap = [day for day in left if day in right]
    if not overlap:
        raise ValueError("No shared closing dates")
    changes = [
        dict(date=r["date"], candidate=r["close"], reference=by_day[r["date"]])
        for r in rows if r["date"] in right and left[r["date"]] != right[r["date"]]
    ]
    worst = _worst(((day, left[day] / right[day] - 1) for day in overlap), limit)
    return dict(compared=len(overlap), different=len(changes), examples=changes[:5],
                candidate_only=sorted(left.keys() - right.keys()), reference_only=sorted(right.keys() - left.keys()),
                differences_sha256=digest(json_bytes(changes)), worst=worst)


def _economic(rows, left, right, limit):
    # Keep exact rational paths until display. Endpoint agreement can conceal
    # both a missing drawdown and a return reversal inside the window.
    daily, path, flips = [], [], []
    x, y = [], []
    top_a = top_b = Fraction(1)
    loss_a = loss_b = Fraction(0)
    for (day, u, a), (_, v, b) in zip(_path(rows, left), _path(rows, right), strict=True):
        if u is None:
            continue
        x.append(u)
        y.append(v)
        if u * v < 0:
            flips.append(day)
        top_a, top_b = max(top_a, a), max(top_b, b)
        loss_a, loss_b = max(loss_a, 1 - a / top_a), max(loss_b, 1 - b / top_b)
        daily.append((day, u - v))
        path.append((day, a - b))
    volatility = None
    if len(x) >= 2:
        with localcontext(Context(prec=80)):
            volatility = _gap(Fraction(_volatility(x) - _volatility(y)), limit)
    return dict(worst_daily=_worst(daily, limit), worst_path=_worst(path, limit),
                terminal=_gap(path[-1][1], limit), max_drawdown=_gap(loss_a - loss_b, limit),
                annualized_volatility=volatility), flips


def _messages(items):
    if not isinstance(items, (tuple, list)) or not all(isinstance(x, str) and x.strip() for x in items):
        raise ValueError("Expected explicit lists of nonempty evidence messages")
    return list(items)


def assess(panel, reference, *, profile, blockers, warnings):
    """Assess selected complete windows. Capture, identity and action checks are additive."""
    if profile not in _LIMITS_BP:
        raise ValueError("Expected a buy_and_hold or periodic policy")
    policy = dict(version=1, profile=profile, limit_bp=_LIMITS_BP[profile],
                  direction="candidate minus reference", price_basis="reference raw close",
                  cash_basis="ex-date reinvestment at each path's close",
                  risk_basis="sample daily standard deviation annualized by sqrt(252)")
    limit = Fraction(policy["limit_bp"]) / 10000
    stop, review = _messages(blockers), _messages(warnings)
    if not isinstance(panel, dict) or not isinstance(reference, dict):
        raise ValueError("Expected candidate and reference panels")
    if not panel or panel.keys() != reference.keys():
        stop.append("Expected identical, nonempty instrument sets")
    details = {}
    sessions = None
    seen = {"candidate": {}, "reference": {}}
    for symbol, rows in sorted(panel.items()):
        result = details[symbol] = dict(raw=None, economic=None, direction_conflicts=None)
        try:
            other = reference.get(symbol)
            left, right = _closes(rows), _closes(other)
            for name, values in (("candidate", left), ("reference", right)):
                prior = seen[name].setdefault(tuple(values.values()), symbol)
                if prior != symbol:
                    stop.append(f"{symbol}: repeated {name} prices across {prior} and {symbol}")
            raw = result["raw"] = _raw(rows, other, left, right, limit)
            if raw["different"]:
                review.append(f"{symbol}: {raw['different']} nonmatching raw closes")
            if raw["worst"]["exceeded"]:
                stop.append(f"{symbol}: raw close gap exceeds policy")
            if raw["candidate_only"] or raw["reference_only"]:
                raise ValueError("Candidate and reference sessions differ")
            if sessions is not None and sessions != left.keys():
                raise ValueError("Different study windows across instruments")
            sessions = left.keys()
            validate_rows(rows)
            metrics, flips = _economic(rows, left, right, limit)
            result.update(economic=metrics, direction_conflicts=flips)
            if flips:
                review.append(f"{symbol}: {len(flips)} opposite return signs")
            for key, metric in metrics.items():
                if metric is None:
                    review.append(f"{symbol}: {key} requires at least two returns")
                elif metric["exceeded"]:
                    stop.append(f"{symbol}: {key} gap exceeds policy")
        except (ArithmeticError, KeyError, TypeError, ValueError) as exc:
            stop.append(f"{symbol}: incomplete or invalid sensitivity inputs ({exc})")
    return dict(status="BLOCKED" if stop else "PASS", blockers=stop, warnings=review,
                sensitivity=details, policy=policy, research_authorized=False)
