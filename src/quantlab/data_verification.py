"""Compare two normalized daily series for one instrument on a caller-supplied calendar."""

import re
from datetime import date
from decimal import Decimal
from fractions import Fraction

from quantlab.codec import digest, json_bytes

_SAMPLE = 5
_BP = Fraction(1, 10_000)
_STATUSES = ("REVIEW", "INCOMPLETE", "UNVERIFIED", "AGREE")


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected YYYY-MM-DD session labels")
    return value


def _sessions(values):
    sessions = tuple(_day(s) for s in values)
    if not sessions or sessions != tuple(sorted(set(sessions))):
        raise ValueError("Supply nonempty unique ascending expected sessions")
    return sessions


def _index(rows, fields):
    result = {}
    previous = None
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"date", *fields}:
            raise ValueError("Expected date and exactly the selected fields")
        day = _day(row["date"])
        if previous is not None and day <= previous:
            raise ValueError("Expected unique ascending observation dates")
        previous = day
        for field, mode in fields.items():
            text = row[field]
            if (not isinstance(text, str) or len(text) > 38 or not re.fullmatch(r"-?[0-9]*\.?[0-9]+", text)
                    or mode == "adjusted_return" and Decimal(text) <= 0):
                raise ValueError(f"Invalid fixed-point {field} on {day}")
        result[day] = row.copy()
    return result


def _coverage(rows, sessions, limit):
    missing = [day for day in sessions if day not in rows]
    unexpected = sorted(rows.keys() - set(sessions))
    return dict(rows_sha256=digest(json_bytes(list(rows.values()))), rows=len(rows),
                missing=len(missing), missing_examples=missing[:limit],
                unexpected=len(unexpected), unexpected_examples=unexpected[:limit])


def _display(value):
    """Keep both sides of the 1 bp or 1 percent boundary visible."""
    text = format(value, ".12g")
    # Ratios of growth factors involve at most four 38-digit terms.
    if text in ("1", "-1") and abs(value) != 1:
        return format(value, ".160g")
    return text


def _summary(mode, expected, compared, differences, examples, worst, *, drift_count=0, **details):
    if mode == "diagnostic":
        status = "UNVERIFIED"
    elif differences or drift_count:
        status = "REVIEW"
    elif not compared or compared < expected:
        status = "INCOMPLETE"
    else:
        status = "AGREE"
    if mode == "adjusted_return":
        details["drift_count"] = drift_count
    return dict(status=status, mode=mode, expected=expected, compared=compared, differences=differences,
                examples=examples, largest_difference=worst, **details)


def _levels(field, mode, sessions, candidate, reference, limit):
    compared = differences = over_one_percent = zero_reference = 0
    examples, large_examples = [], []
    largest = worst = largest_pct = worst_pct = None
    neighbors = {side: dict(checked=0, matches=0) for side in ("previous", "next")}
    for i, day in enumerate(sessions):
        if day not in candidate or day not in reference:
            continue
        compared += 1
        left, right = candidate[day][field], reference[day][field]
        if Decimal(left) == Decimal(right):
            continue
        differences += 1
        base = abs(Fraction(right))
        gap = abs(Fraction(left) - Fraction(right))
        pct = 100 * gap / base if base else None
        detail = dict(date=day, candidate=left, reference=right,
                      gap_percent=_display(pct) if pct is not None else None)
        if limit is None or len(examples) < limit:
            examples.append(detail)
        if largest is None or gap > largest:
            largest, worst = gap, detail
        if pct is None:
            zero_reference += 1
        else:
            if largest_pct is None or pct > largest_pct:
                largest_pct, worst_pct = pct, detail
            if pct > 1:
                over_one_percent += 1
                if limit is None or len(large_examples) < limit:
                    large_examples.append(detail)
        # Compare only mismatches, never search further across a missing session.
        for side, j in (("previous", i - 1), ("next", i + 1)):
            if 0 <= j < len(sessions) and sessions[j] in reference:
                neighbors[side]["checked"] += 1
                if Decimal(left) == Decimal(reference[sessions[j]][field]):
                    neighbors[side]["matches"] += 1
    return _summary(mode, len(sessions), compared, differences, examples, worst,
                    adjacent_reference=neighbors, differences_over_one_percent=over_one_percent,
                    over_one_percent_examples=large_examples, largest_percent_difference=worst_pct,
                    differences_from_zero=zero_reference)


def _returns(field, sessions, candidate, reference, limit):
    """Check both one-day errors and drift within each uninterrupted run of paired closes."""
    compared = differences = drift_count = 0
    examples, drift_examples = [], []
    previous = peak = largest = worst = None
    peak_detail = None
    relative = None
    for day in sessions:
        if day not in candidate or day not in reference:
            previous = None
            continue
        left, right = Fraction(candidate[day][field]), Fraction(reference[day][field])
        if previous is None:
            start, anchor = day, left / right
            previous = day, left, right
            continue
        compared += 1
        prior, a, b = previous
        previous = day, left, right
        gap = abs(left / a - right / b)
        if gap > _BP:
            differences += 1
            detail = dict(date=day, prior=prior, candidate=candidate[day][field],
                          reference=reference[day][field], prior_candidate=candidate[prior][field],
                          prior_reference=reference[prior][field], gap_bp=_display(gap * 10_000))
            if limit is None or len(examples) < limit:
                examples.append(detail)
            if largest is None or gap > largest:
                worst = detail
        if largest is None or gap > largest:
            largest = gap

        # Dividing the two growth factors cancels a constant rebasing of either series.
        relative = left / right / anchor - 1
        if peak is None or abs(relative) > abs(peak):
            peak = relative
            peak_detail = dict(start=start, date=day, signed_bp=_display(peak * 10_000))
        if abs(relative) > _BP:
            drift_count += 1
            if limit is None or len(drift_examples) < limit:
                drift_examples.append(dict(start=start, date=day, signed_bp=_display(relative * 10_000)))

    expected = len(sessions) - 1
    return _summary("adjusted_return", expected, compared, differences, examples, worst,
                    tolerance_bp=1, max_abs_daily_gap_bp=_display(largest * 10_000) if compared else None,
                    peak_relative_gap=peak_detail, drift_count=drift_count, drift_examples=drift_examples,
                    end_relative_gap_bp=_display(relative * 10_000) if compared and compared == expected else None)


def combined_status(statuses):
    statuses = set(statuses)
    if not statuses or statuses.difference(_STATUSES):
        raise ValueError("Expected one or more known verification statuses")
    return next(s for s in _STATUSES if s in statuses)


def verify_series(candidate, reference, *, sessions, fields, all_differences=False) -> dict:
    """Compare an explicit window of one instrument, with no filling, shifting or approval.

    Supply ordered ISO session strings and ordered rows of fixed-point strings.
    Map each column to exact, adjusted_return (1 bp daily and relative path),
    or diagnostic (unconfirmed units). Dates outside the calendar are unexpected.
    Set all_differences to include every level and daily mismatch and coverage gap.
    """
    sessions = _sessions(sessions)
    if (not isinstance(fields, dict) or not fields
            or any(not isinstance(f, str) or not f or f == "date"
                   or mode not in ("exact", "adjusted_return", "diagnostic") for f, mode in fields.items())):
        raise ValueError("Specify a comparison rule for each field")
    if type(all_differences) is not bool:
        raise ValueError("Expected a boolean for all_differences")
    limit = None if all_differences else _SAMPLE
    left, right = _index(candidate, fields), _index(reference, fields)
    coverage = dict(candidate=_coverage(left, sessions, limit), reference=_coverage(right, sessions, limit))
    checks = {}
    for field, mode in fields.items():
        if mode == "adjusted_return":
            checks[field] = _returns(field, sessions, left, right, limit)
        else:
            checks[field] = _levels(field, mode, sessions, left, right, limit)
    statuses = [check["status"] for check in checks.values()]
    if any(side["unexpected"] for side in coverage.values()):
        statuses.append("REVIEW")
    if any(side["missing"] for side in coverage.values()):
        statuses.append("INCOMPLETE")
    return dict(schema=2, status=combined_status(statuses), research_authorized=False,
                start=sessions[0], through=sessions[-1], expected_sessions=len(sessions), example_limit=limit,
                sessions_sha256=digest(json_bytes(sessions)), coverage=coverage, fields=checks)
