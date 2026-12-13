"""Read-only explanations for normalized USD ETF bars. Never select a winning price."""

from collections.abc import Mapping
from fractions import Fraction
from itertools import groupby, pairwise
from statistics import median

from quantlab.codec import digest, json_bytes
from quantlab.data_verification import _BP, _SAMPLE, _coverage, _display, _index, _sessions

_OHL = ("open", "high", "low")
_RAW = (*_OHL, "close", "volume")
_HALF_CENT = Fraction(1, 200)
_CENT_TAIL = Fraction(3, 10**14)
_WINDOW_SPLITS = object()


def _bp(value, schema):
    if value is None:
        return None
    scaled = value * 10_000
    text = _display(scaled)
    # Additional cutoffs here are 10 bp, 10% (OHL) and 30% (large moves).
    if schema == 2 and text.lstrip("-") in ("10", "1000", "3000") and scaled != int(text):
        return format(scaled, f".{len(str(scaled.denominator)) + 6}g")
    return text


def _cent_value(value):
    """Sensitivity check only. Never replace the observed price."""
    cent = Fraction(round(value * 100), 100)
    return cent if cent > 0 and abs(value - cent) <= _CENT_TAIL else value


def _same_cent(a, b):
    cent = Fraction(round(a * 100), 100)
    return max(abs(a - cent), abs(b - cent)) <= _CENT_TAIL


class _Findings:
    """Keep examples bounded per reason, without losing a late maximum."""

    def __init__(self, limit, schema):
        self.schema = schema
        self.limit = limit
        self.groups = {}
        self.peaks = {}

    def bp(self, value):
        return _bp(value, self.schema)

    def add(self, reason, severity, evidence, *, size=None, resolution="unresolved"):
        group = self.groups.setdefault(reason, dict(severity=severity, resolution=resolution, count=0, examples=[]))
        group["count"] += 1
        if self.limit is None or group["count"] <= self.limit:
            group["examples"].append(evidence)
        if size is not None and size > self.peaks.get(reason, -1):
            self.peaks[reason] = size
            group["largest"] = evidence


def _bars(rows, fields, sessions, side, findings):
    original = _index(rows, dict.fromkeys(fields, "exact"))
    usable = {}
    for day in sessions:
        if day not in original:
            continue
        row = original[day]
        values = {k: Fraction(row[k]) for k in fields}
        if min(values.values()) <= 0 or ("open" in values and not (
                values["low"] <= min(values["open"], values["close"])
                <= max(values["open"], values["close"]) <= values["high"])):
            findings.add("invalid_bar", "high", dict(side=side, bar=row))
            continue
        usable[day] = values
    for prior, day in pairwise(sessions):
        if prior not in usable or day not in usable:
            continue
        a, b = usable[prior], usable[day]
        if a["close"] == b["close"] and a["volume"] == b["volume"]:
            duplicate = "open" in a and all(a[k] == b[k] for k in _OHL)
            findings.add("repeated_raw_bar" if duplicate else "repeated_close_volume", "review",
                         dict(side=side, previous=original[prior], current=original[day]))
    coverage = _coverage(original, sessions, findings.limit)
    coverage["usable_sessions"] = len(usable)
    return original, usable, coverage


def _actions(rows, field, sessions, *, allow_later=False):
    if isinstance(rows, (str, bytes, Mapping)):
        raise ValueError("Expected explicit action rows")
    events = _index(rows, {field: "exact"})
    if any(day < sessions[0] or (not allow_later and day > sessions[-1]) for day in events):
        raise ValueError("Restrict actions to the requested window")
    for row in events.values():
        value = Fraction(row[field])
        if value <= 0 or (field == "ratio" and value == 1):
            raise ValueError(f"Invalid action {field}")
    return {day: row[field] for day, row in events.items()}


def _adjustments(original, bars, sessions, cash, splits, findings):
    checked = economic_gaps = backward_checked = backward_gaps = factor_gaps = 0
    max_economic = max_backward = None
    unchecked = cash.keys() | splits.keys()
    for prior, day in pairwise(sessions):
        if prior not in bars or day not in bars:
            continue
        unchecked.discard(day)
        checked += 1
        before, after = bars[prior], bars[day]
        ratio, amount = Fraction(splits.get(day, "1")), Fraction(cash.get(day, "0"))
        observed = after["adjusted_close"] / before["adjusted_close"]
        previous = before["close"] / ratio
        economic = (after["close"] + amount) / previous
        price_only = after["close"] / previous
        backward = after["close"] / (previous - amount) if previous > amount else None
        error = abs(observed - economic)
        economic_gaps += error > _BP
        max_economic = max(max_economic or 0, error)
        residual = factor_error = None
        if backward is not None:
            residual = abs(observed - backward)
            max_backward = max(max_backward or 0, residual)
            factor_error = residual / observed
            backward_checked += 1
            backward_gaps += residual > _BP
            factor_gaps += factor_error > _BP
        large = abs(economic - 1) >= Fraction(3, 10)
        if backward is not None and max(error, residual, factor_error) <= _BP and not large:
            continue
        evidence = dict(date=day, previous=original[prior], current=original[day],
                        cash=cash.get(day), split=splits.get(day), observed_bp=findings.bp(observed - 1),
                        economic_bp=findings.bp(economic - 1), price_only_bp=findings.bp(price_only - 1),
                        backward_bp=findings.bp(backward - 1) if backward is not None else None,
                        economic_gap_bp=findings.bp(error), backward_gap_bp=findings.bp(residual),
                        factor_gap_bp=findings.bp(factor_error))
        if large:
            findings.add("large_move", "high", evidence, size=abs(economic - 1))
        if backward is None:
            findings.add("nonpositive_ex_basis", "high", evidence)
        elif error > _BP and amount and max(residual, factor_error) <= _BP:
            findings.add("consistent_with_backward_adjustment", "info", evidence, size=error,
                         resolution="convention_only")
        elif max(error, residual, factor_error) > _BP:
            if amount and error <= _BP:
                reason = "consistent_with_cash_reinvestment"
            elif amount and abs(observed - price_only) <= _BP:
                reason = "possible_price_only"
            else:
                reason = "unexplained_adjustment"
            severity = "review" if reason == "consistent_with_cash_reinvestment" else "high"
            findings.add(reason, severity, evidence, size=max(error, residual, factor_error))
    for day in sorted(unchecked):
        findings.add("action_without_interval", "review", dict(date=day, cash=cash.get(day), split=splits.get(day)))
    result = dict(checked=checked, dividends=len(cash), splits=len(splits), unchecked_actions=len(unchecked),
                  max_economic_gap_bp=findings.bp(max_economic), max_backward_gap_bp=findings.bp(max_backward),
                  actions_sha256=digest(json_bytes(dict(dividends=cash, splits=splits))))
    if findings.schema == 2:
        result.update(economic_gaps_over_one_bp=economic_gaps, backward_checked=backward_checked,
                      backward_gaps_over_one_bp=backward_gaps, factor_gaps_over_one_bp=factor_gaps)
    return result


def _volume(left, right, days, splits, bases):
    post, traded = "provider_post_split_shares", "as_traded_shares"
    direction = {(post, traded): 1, (traded, post): -1}.get(bases) if splits is not None else None
    eras = []
    # A provider can rescale the entire series after the requested window.
    factor = Fraction(1)
    for day, ratio in (splits or {}).items():
        if day > days[-1]:
            factor *= Fraction(ratio)
    by_day = {}
    for day in reversed(days):
        by_day[day] = factor
        if splits and day in splits:
            factor *= Fraction(splits[day])
    for factor, group in groupby(days, key=by_day.get):
        span = list(group)
        ratios = [left[d]["volume"] / right[d]["volume"] for d in span if d in left and d in right]
        if not ratios:
            continue
        expected = factor ** direction if direction is not None else None
        scaled = None if expected is None else sum(abs(r / expected - 1) <= Fraction(1, 100) for r in ratios)
        eras.append(dict(start=span[0], through=span[-1], compared=len(ratios), median_ratio=_display(median(ratios)),
                         within_one_percent_of_parity=sum(abs(r - 1) <= Fraction(1, 100) for r in ratios),
                         split_hypothesis_ratio=_display(expected) if expected is not None else None,
                         within_one_percent_of_hypothesis=scaled))
    return dict(candidate_basis=bases[0], reference_basis=bases[1], diagnostic_only=True, eras=eras)


def _impact(prior, day, left, right, originals, splits, findings):
    ratio = Fraction(splits.get(day, "1"))
    a, b = (side[day]["close"] * ratio / side[prior]["close"] - 1 for side in (left, right))
    detail = dict(prior=prior, date=day, split=splits.get(day), candidate_bp=findings.bp(a), reference_bp=findings.bp(b),
                  gap_bp=findings.bp(a - b), direction_flip=a * b < 0, over_one_bp=abs(a - b) > _BP,
                  closes={name: [rows[prior]["close"], rows[day]["close"]] for name, rows in originals.items()})
    return detail, abs(a - b)


def _intervals(left, right, originals, sessions, splits, findings):
    """Each interval is counted once, even when both its endpoints disagree."""
    compared = over_bp = flips = 0
    changes = {}
    for prior, day in pairwise(sessions):
        if any(d not in left or d not in right for d in (prior, day)):
            continue
        compared += 1
        if all(left[d]["close"] == right[d]["close"] for d in (prior, day)):
            continue
        detail, gap = _impact(prior, day, left, right, originals, splits, findings)
        if findings.schema == 2 and detail["direction_flip"]:
            ratio = Fraction(splits.get(day, "1"))
            # A sign that disappears at the common cent precision is ambiguous,
            # even when the other feed's return makes the gap very large.
            a, b = (ratio * _cent_value(side[day]["close"]) - _cent_value(side[prior]["close"])
                    for side in (left, right))
            if a * b >= 0:
                detail.update(direction_flip=False, literal_direction_flip=True)
                findings.add("precision_sensitive_direction_flip", "review", detail, size=gap)
        changes[day] = detail
        if detail["over_one_bp"]:
            over_bp += 1
            findings.add("price_return_over_one_bp", "review", detail, size=gap)
        if detail["direction_flip"]:
            flips += 1
            findings.add("price_return_direction_flip", "high", detail, size=gap)
    return changes, dict(compared=compared, over_one_bp=over_bp, direction_flips=flips)


def _compare(left, right, originals, sessions, splits, findings):
    changes, intervals = _intervals(left, right, originals, sessions, splits, findings)
    outside_over_bp = 0
    compared = unequal = over_bp = extreme = ohl_compared = 0
    peak = None
    largest = None
    for i, day in enumerate(sessions):
        if day not in left or day not in right:
            continue
        compared += 1
        a, b = left[day], right[day]
        pair = dict(date=day, **{name: rows[day] for name, rows in originals.items()})
        if "open" in b:
            ohl_compared += 1
            for k in _OHL:
                gap = abs(b[k] / a[k] - 1)
                if gap > Fraction(1, 10):
                    extreme += 1
                    findings.add("extreme_ohl", "high", dict(pair, field=k, gap_bp_of_candidate=findings.bp(gap)), size=gap)
        delta = abs(a["close"] - b["close"])
        if not delta:
            continue
        unequal += 1
        gap = a["close"] / b["close"] - 1
        over_bp += abs(gap) > _BP
        tail = _same_cent(a["close"], b["close"])
        precision = "cent_tail" if tail else "within_half_cent" if delta <= _HALF_CENT else "above_half_cent"
        into = changes.get(day)
        out = changes.get(sessions[i + 1]) if i + 1 < len(sessions) else None
        detail = dict(pair, gap_bp=findings.bp(gap), precision=precision, into=into, out=out,
                      ohl_within_half_cent=all(abs(a[k] - b[k]) <= _HALF_CENT for k in _OHL) if "open" in b else None)
        if peak is None or abs(gap) > peak:
            peak, largest = abs(gap), detail
        outside, edge_tails = [], []
        for side, bar, other in (("reference", a, b), ("candidate", b, a)):
            if "low" in bar and not bar["low"] <= other["close"] <= bar["high"]:
                # Compare to the violated edge, even if the two closes differ materially.
                edge = bar["low"] if other["close"] < bar["low"] else bar["high"]
                if _same_cent(edge, other["close"]):
                    edge_tails.append(side)
                else:
                    outside.append(side)
        if edge_tails:
            findings.add("cent_tail_outside_range", "info", dict(detail, outside=edge_tails))
        if outside:
            outside_over_bp += abs(gap) > _BP
            findings.add("close_outside_other_range", "review", dict(detail, outside=outside), size=abs(gap))
        if abs(gap) > 10 * _BP:
            reason, severity = "close_over_ten_bp", "high"
        elif abs(gap) > _BP:
            reason, severity = "close_one_to_ten_bp", "review"
        else:
            reason, severity = "close_" + precision, "info" if tail else "review"
        findings.add(reason, severity, detail, size=abs(gap))
    return dict(compared=compared, unequal=unequal, over_one_bp=over_bp, extreme_ohl=extreme,
                ohl_compared=ohl_compared,
                outside_range_over_one_bp=outside_over_bp, price_returns=intervals, largest=largest)


def _limitations(report):
    """Surface gaps even when zero comparisons yield zero discrepancies."""
    issues = []
    for side, coverage in report["coverage"].items():
        if coverage["usable_sessions"] < report["expected_sessions"]:
            issues.append(side + "_incomplete")
        if coverage["unexpected"]:
            issues.append(side + "_unexpected_dates")
    if report["adjustments"] is None:
        issues.append("actions_unavailable")
    elif not report["adjustments"]["checked"]:
        issues.append("no_adjustment_intervals")
    if report["closes"] is None:
        issues.append("no_reference")
    elif not report["closes"]["price_returns"]["compared"]:
        issues.append("no_paired_intervals")
    volume = report["volume"]
    if volume and {volume["candidate_basis"], volume["reference_basis"]} == {
            "as_traded_shares", "provider_post_split_shares"} and volume["split_events"] is None:
        issues.append("volume_splits_unavailable")
    return issues


def diagnose_bars(candidate, *, sessions, dividends=None, splits=None, reference=None,
                  candidate_volume_basis=None, reference_volume_basis=None, volume_splits=_WINDOW_SPLITS,
                  all_differences=False, schema=2):
    """Screen one ETF. Supply full candidate bars and optional raw OHLCV or close/volume rows.

    Explicit empty ledgers mean no reported actions. Omitting both disables adjustment
    tests. Price returns use the candidate's split schedule on both raw feeds.
    For volume, supply the post-split feed's ledger from the first day through
    its capture cutoff, including later events even for a shorter price window.
    Omit volume_splits to use only a candidate's in-window splits. Explicit
    None disables the hypothesis when a capture lacks adequate coverage.
    """
    if type(schema) is not int or schema not in (1, 2):
        raise ValueError("Unknown bar diagnostics schema")
    if volume_splits is not _WINDOW_SPLITS and volume_splits is not None and (schema != 2 or reference is None):
        raise ValueError("Volume splits require a schema 2 comparison")
    days = _sessions(sessions)
    if len(days) < 2 or type(all_differences) is not bool:
        raise ValueError("Expected at least two sessions and a boolean for all_differences")
    if (dividends is None) != (splits is None):
        raise ValueError("Supply both action ledgers or neither")
    findings = _Findings(None if all_differences else _SAMPLE, schema)
    original, left, coverage = _bars(candidate, (*_RAW, "adjusted_close"), days, "candidate", findings)
    report = dict(schema=schema, purpose="bar_diagnostics_only", research_authorized=False, example_limit=findings.limit,
                  start=days[0], through=days[-1], expected_sessions=len(days), sessions_sha256=digest(json_bytes(days)),
                  coverage=dict(candidate=coverage), adjustments=None, closes=None, volume=None, findings=findings.groups)
    ratios = {}
    if dividends is not None:
        cash = _actions(dividends, "amount", days)
        ratios = _actions(splits, "ratio", days)
        report["adjustments"] = _adjustments(original, left, days, cash, ratios, findings)
    if reference is not None:
        rows = list(reference)
        fields = ("close", "volume") if rows and isinstance(rows[0], dict) and "open" not in rows[0] else _RAW
        other, right, coverage = _bars(rows, fields, days, "reference", findings)
        report["coverage"]["reference"] = coverage
        report["closes"] = _compare(left, right, dict(candidate=original, reference=other), days, ratios, findings)
        report["closes"]["split_basis"] = "candidate_reported" if splits is not None else "unadjusted"
        schedule = ratios if splits is not None else None
        if schema == 2:
            if volume_splits is not _WINDOW_SPLITS:
                schedule = None if volume_splits is None else _actions(volume_splits, "ratio", days, allow_later=True)
            elif reference_volume_basis == "provider_post_split_shares":
                schedule = None
            if schedule and any(d <= days[-1] for d in schedule.keys() - set(days)):
                schedule = None
        report["volume"] = _volume(left, right, days, schedule, (candidate_volume_basis, reference_volume_basis))
        if schema == 2:
            report["volume"]["split_events"] = schedule
    if schema == 2:
        report["limitations"] = _limitations(report)
    return report
