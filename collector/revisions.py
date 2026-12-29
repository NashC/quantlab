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


def _shares(volume, day, schedule):
    shares = Fraction(volume)
    for ex_date, ratio in schedule.items():
        if ratio <= 0:
            raise ValueError("Invalid split terms")
        if ex_date > day:
            shares /= Fraction(ratio)
    return shares


def _bars(old, new, days, old_splits, new_splits):
    previous = None
    for day in days:
        before, after = old[day], new[day]
        for field, a, b in zip(_RAW, before[:-1], after[:-1], strict=True):
            if field == "volume" and old_splits is not None:
                a = _shares(a, day, old_splits)
                b = _shares(b, day, new_splits)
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


def compare(kind, old, new, old_sessions, sessions, *, old_splits=None, new_splits=None, legacy=False):
    """Return JSON-ready evidence for one endpoint normalized by collect.normalize.

    The caller supplies sorted sessions from the same pinned calendar. Split notices also cover new ex-dates.
    Supply both vintage schedules to compare as-traded shares. Null denotes an absent event or
    missing optional date. Numeric values are strings and returns are fractions of one.
    A single common bar still allows raw comparisons but cannot establish a return.
    """
    if (old_splits is None) != (new_splits is None):
        raise ValueError("Both split schedules required")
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
        events = days
        if kind == "splits" and not legacy and sessions:
            events = sorted(d for d in old.keys() | new.keys() if d >= sessions[0])
        changes = list(_bars(old, new, days, old_splits, new_splits) if kind == "eod"
                       else _actions(kind, old, new, events))

    review = bool(changes or status == "insufficient_overlap"
                  or (kind == "splits" and new) or (kind == "div" and (legacy or old) and not new))
    return dict(status=status, overlap_sessions=len(days), changes=changes, review=review)
