"""P23.2 retrospective attribution of the P22 EWMA minus baseline wealth gap."""

from dataclasses import dataclass
from decimal import Context, Decimal as D, localcontext
from itertools import groupby

from quantlab.historian import require
from quantlab.research_engine import _date, _ledger_number
from quantlab.strategy_audit import _same


@dataclass(frozen=True)
class _Close:
    day: str
    spy: D
    bil: D
    weight: D
    wealth: D
    net: D
    drag: D


def _read(rows):
    """Check each account separately so equal errors cannot cancel in the gap."""
    path = []
    capital = D(10000)
    for row in rows:
        require(isinstance(row, dict), "Expected a portfolio ledger row")
        day = _date(row.get("date")).isoformat()
        require(not path or day > path[-1].day, "Unordered attribution sessions")
        sleeves = row.get("sleeves")
        require(isinstance(sleeves, dict) and sleeves.keys() == {"SPY", "BIL"}
                and all(isinstance(s, dict) for s in sleeves.values()), "Expected SPY and BIL holdings")
        wealth = _ledger_number(row, "wealth_usd")
        spy, bil = (_ledger_number(sleeves[s], "total_index") for s in ("SPY", "BIL"))
        require(min(spy, bil, wealth) > 0, "Expected positive indices and wealth")
        weight = _ledger_number(sleeves["SPY"], "weight")
        _same(weight + _ledger_number(sleeves["BIL"], "weight"), D(1), "invested weights")
        for sleeve in sleeves.values():
            _same(_ledger_number(sleeve, "after_usd"), _ledger_number(sleeve, "weight") * wealth,
                  "closing holdings")
        gross = D(0)
        if path:
            prior = path[-1]
            gross = prior.weight * (spy / prior.spy - 1) + (1 - prior.weight) * (bil / prior.bil - 1)
        cost = _ledger_number(row, "cost_usd")
        _same(cost, _ledger_number(row, "fees_usd") + _ledger_number(row, "slippage_usd"), "execution costs")
        drag = cost / capital
        net = _ledger_number(row, "net_return")
        _same(_ledger_number(row, "gross_return"), gross, "gross attribution return")
        _same(net, gross - drag, "net attribution return")
        _same(wealth, capital * (1 + net), "attribution wealth")
        path.append(_Close(day, spy, bil, weight, wealth, net, drag))
        capital = wealth
    return path


def _summary(exposure, timing, fees, difference):
    _same(exposure + timing + fees, difference, "linked dollar attribution")
    return dict(exposure_usd=str(exposure), timing_usd=str(timing),
                fees_usd=str(fees), difference_usd=str(difference))


def evaluate(baseline, ewma):
    """Link each earning day's return difference to full-period terminal dollars.

    The average weight gap includes every close earning a subsequent return.
    Only costs apply on entry. Year rows partition the terminal gap by date,
    keeping the same full-sample exposure reference throughout.
    """
    require(isinstance(baseline, list) and isinstance(ewma, list) and len(baseline) == len(ewma) >= 2,
            "Expected paired ledgers with at least one return interval")
    with localcontext(Context(prec=80)):
        base, recent = _read(baseline), _read(ewma)
        for a, b, left, right in zip(base, recent, baseline, ewma, strict=True):
            require((a.day, a.spy, a.bil) == (b.day, b.spy, b.bil)
                    and left.get("close_utc") == right.get("close_utc")
                    and all(left["sleeves"][s].get("close") == right["sleeves"][s].get("close")
                            for s in ("SPY", "BIL")), "Misaligned attribution inputs")

        gaps = [b.weight - a.weight for a, b in zip(base[:-1], recent[:-1], strict=True)]
        mean = sum(gaps) / len(gaps)
        terminal = base[-1].wealth
        years = []
        # The linked change telescopes from equal initial capital to the
        # ending wealth gap. Check each year against its boundary balances.
        boundary = terminal
        for year, indices in groupby(range(len(base)), lambda i: base[i].day[:4]):
            exposure = timing = fees = D(0)
            for i in indices:
                a, b = base[i], recent[i]
                spread = gap = D(0)
                capital = D(10000)
                if i:
                    spread = a.spy / base[i-1].spy - a.bil / base[i-1].bil
                    gap = gaps[i-1]
                    capital = recent[i-1].wealth
                fee_return = a.drag - b.drag
                _same(gap * spread + fee_return, b.net - a.net, "daily attribution")
                # Future baseline growth is net of all subsequent costs.
                link = capital * terminal / a.wealth
                exposure += mean * spread * link
                timing += (gap - mean) * spread * link
                fees += fee_return * link
            end = b.wealth * terminal / a.wealth
            years.append(dict(year=year, **_summary(exposure, timing, fees, end - boundary)))
            boundary = end

        def combined(field):
            return sum(D(row[field]) for row in years)

        difference = recent[-1].wealth - terminal
        _same(combined("difference_usd"), difference, "annual attribution")
        total = _summary(combined("exposure_usd"), combined("timing_usd"), combined("fees_usd"), difference)
        return dict(mean_spy_weight_gap=str(mean), total=total, years=years)
