"""Compare two validated daily EODHD snapshots without rewriting either one."""
from decimal import Context, Decimal, localcontext
from fractions import Fraction

_RAW = ("open", "high", "low", "close", "volume")
_ACTIONS = {"div": "unadjustedValue", "splits": "split_ratio"}
_ONE_BP = Fraction(1, 10_000)


def _return_text(value):
    # Make replay independent of the caller's decimal precision.
    with localcontext(Context(prec=28)):
        return str(Decimal(value.numerator) / Decimal(value.denominator))


def _bars(old, new, days):
    previous = None
    for day in days:
        before, after = old[day], new[day]
        for field, a, b in zip(_RAW, before[:-1], after[:-1], strict=True):
            if a != b:
                yield dict(date=day, field=field, prior=str(a), current=str(b))

        # A dividend can rebase a full year of adjusted prices. Compare consecutive
        # within-vintage returns instead. Test the strict threshold before rounding.
        if previous is not None:
            left, right = old[previous][-1], new[previous][-1]
            if left != right or before[-1] != after[-1]:
                prior = Fraction(before[-1]) / Fraction(left) - 1
                current = Fraction(after[-1]) / Fraction(right) - 1
                if abs(current - prior) > _ONE_BP:
                    yield dict(date=day, field="adjusted_return", from_date=previous,
                               prior=_return_text(prior), current=_return_text(current))
        previous = day


def _fields(kind, value):
    if isinstance(value, dict):
        return value
    return {_ACTIONS[kind]: value}


def _actions(kind, old, new, days):
    for day in days:
        before = _fields(kind, old.get(day))
        after = _fields(kind, new.get(day))
        for field in sorted(before.keys() | after.keys()):
            a, b = before.get(field), after.get(field)
            if a != b:
                yield dict(date=day, field=field,
                           prior=None if a is None else str(a),
                           current=None if b is None else str(b))


def compare(kind, old, new, old_sessions, sessions):
    """Return JSON-ready evidence for one endpoint normalized by collect.normalize.

    The caller supplies sorted sessions from the same pinned calendar. Only shared
    sessions count, including for sparse actions. Null denotes an absent event or
    missing optional date. Numeric values are strings and returns are fractions of one.
    A single common bar still allows raw comparisons but cannot establish a return.
    """
    if kind != "eod" and kind not in _ACTIONS:
        raise ValueError("Unknown revision endpoint")
    if (old is None) != (old_sessions is None):
        raise ValueError("Incomplete revision baseline")

    days = []
    changes = []
    status = "baseline"
    if old is not None:
        prior_days = set(old_sessions)
        days = [day for day in sessions if day in prior_days]
        minimum = 2 if kind == "eod" else 1
        status = "compared" if len(days) >= minimum else "insufficient_overlap"
        changes = list(_bars(old, new, days) if kind == "eod" else _actions(kind, old, new, days))

    review = bool(changes or status == "insufficient_overlap"
                  or (kind == "splits" and new) or (kind == "div" and not new))
    return dict(status=status, overlap_sessions=len(days), changes=changes, review=review)
