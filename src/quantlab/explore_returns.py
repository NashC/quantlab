"""Build an exploratory economic return index and check vendor adjustment conventions."""

from fractions import Fraction

from quantlab import research_engine
from quantlab.research_actions import decimal_text, growth
from quantlab.return_reconstruction import _bp

# Absolute difference between gross returns, measured before rounding.
DAILY_LIMIT_BP = 1
PATH_LIMIT_BP = 1


def _positive(value):
    number = research_engine._amount(value)
    if number <= 0:
        raise ValueError("Expected a positive close or split ratio")
    return Fraction(number)


def _comparison(observed, reinvested, backward):
    economic_gap = abs(observed - reinvested)
    discount_gap = abs(observed - backward)
    economic_fit = economic_gap * 10_000 <= DAILY_LIMIT_BP
    discount_fit = discount_gap * 10_000 <= DAILY_LIMIT_BP
    if economic_fit and discount_fit:
        convention = "both"
    elif economic_fit:
        convention = "reinvested"
    elif discount_fit:
        convention = "backward"
    else:
        convention = "neither"
    return convention, economic_gap, min(economic_gap, discount_gap)


def reconstruct(terms):
    """Return diagnostics and complete simulator rows for one screened instrument.

    Cash is per new share. An adjusted quote is only a cross-check, never
    another payment. The backward-discount path reduces yesterday's price
    by cash, while the economic path reinvests at today's close.
    """
    report = dict(blockers=[], warnings=[], intervals=0, cash_days=0, split_days=0,
                  daily_limit_bp=DAILY_LIMIT_BP, worst_residual=None, worst_economic_gap=None,
                  convention_counts=dict(both=0, reinvested=0, backward=0, neither=0),
                  backward_only_dates=[], path_limit_bp=PATH_LIMIT_BP, paths={}, matching_conventions=[])
    if not isinstance(terms, list) or len(terms) < 2:
        report["blockers"].append("Require at least two closing observations")
        return report, []

    rows = []
    index = backward_index = Fraction(1)
    worst_path = {}
    rejected = {}
    worst_residual = worst_economic = None
    day = "opening"
    try:
        for term in terms:
            if not isinstance(term, dict):
                raise ValueError("Expected a closing observation")
            day = term.get("date", "undated")
            close = _positive(term["close"])
            adjusted = _positive(term["adjusted_close"])
            if not rows:
                if term["cash"] is not None or term["split"] is not None:
                    raise ValueError("Opening record must exclude actions")
                rows.append(dict(term, total_return=None, total_index="1"))
                first_adjusted = adjusted
                prior_close, prior_adjusted = close, adjusted
                continue

            cash = Fraction(research_engine._amount(term["cash"]))
            split = _positive(term["split"])
            if cash and split != 1:
                raise ValueError("Simultaneous cash and split require share-basis review")
            basis = prior_close / split
            if cash >= basis:
                raise ValueError("Nonpositive ex-distribution basis")

            factor = growth(prior_close, close, cash, split)
            backward = close / (basis - cash)
            observed = adjusted / prior_adjusted
            convention, gap, residual = _comparison(observed, factor, backward)
            report["intervals"] += 1
            report["cash_days"] += int(cash > 0)
            report["split_days"] += int(split != 1)
            report["convention_counts"][convention] += 1
            if worst_residual is None or residual > worst_residual:
                worst_residual = residual
                report["worst_residual"] = dict(date=day, absolute_bp=_bp(residual), convention=convention)
            if worst_economic is None or gap > worst_economic:
                worst_economic = gap
                report["worst_economic_gap"] = dict(date=day, absolute_bp=_bp(gap), convention=convention)
            if convention == "neither":
                report["blockers"].append(
                    f"{day} unexplained adjusted return gap exceeds {DAILY_LIMIT_BP} bp "
                    f"(reinvestment {_bp(gap)} bp, backward discount {_bp(abs(observed - backward))} bp)"
                )
            elif convention == "backward":
                report["backward_only_dates"].append(day)

            index *= factor
            backward_index *= backward
            # A single convention must explain the entire window. Favoring
            # whichever fits each day can hide alternating errors or slow drift.
            observed_index = adjusted / first_adjusted
            for name, level, daily_gap in (("reinvested", index, gap),
                                            ("backward", backward_index, abs(observed - backward))):
                difference = observed_index - level
                if name not in worst_path or abs(difference) > worst_path[name][0]:
                    worst_path[name] = abs(difference), day
                if name not in rejected:
                    if daily_gap * 10000 > DAILY_LIMIT_BP:
                        rejected[name] = dict(date=day, test="daily", absolute_bp=_bp(daily_gap))
                    elif abs(difference) * 10000 > PATH_LIMIT_BP:
                        rejected[name] = dict(date=day, test="path", absolute_bp=_bp(abs(difference)))
            rows.append(dict(term, total_return=decimal_text(factor - 1), total_index=decimal_text(index)))
            prior_close, prior_adjusted = close, adjusted
    except (KeyError, ValueError) as exc:
        report["blockers"].append(f"{day} invalid exploratory terms ({exc})")
        return report, []

    try:
        research_engine.validate_rows(rows)
    except ValueError as exc:
        report["blockers"].append(str(exc))

    for name, level in (("reinvested", index), ("backward", backward_index)):
        maximum, date = worst_path[name]
        report["paths"][name] = dict(worst_date=date, max_absolute_bp=_bp(maximum),
                                     terminal_adjusted_minus_model_bp=_bp(observed_index - level),
                                     first_breach=rejected.get(name))
        if name not in rejected:
            report["matching_conventions"].append(name)
    if not report["matching_conventions"] and not report["blockers"]:
        failed = max(item["date"] for item in rejected.values())
        report["blockers"].append(
            f"{failed} no single adjustment convention fits both the daily and cumulative limits")
    if report["matching_conventions"] == ["backward"] and not report["backward_only_dates"]:
        report["warnings"].append(
            "Only backward discounting explains the adjusted path. The ledger uses ex-date reinvestment.")
    if report["backward_only_dates"]:
        report["warnings"].append(
            "Some adjusted returns fit only backward cash discounting. The ledger reinvests at the ex-date close."
        )
    return report, [] if report["blockers"] else rows
