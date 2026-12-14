"""Local loss and recovery inside fixed stress windows of an existing study."""

from datetime import date
from decimal import Context, Decimal, localcontext

from quantlab.calendar import xnys
from quantlab.contracts import DataKind
from quantlab.diagnostics import drawdown_detail
from quantlab.portfolio import PortfolioResult, Rebalance
from quantlab.study_registration import STRESS_WINDOWS, WEIGHTS


def _check_sleeves(portfolio):
    """Check every mark, including recovery observations after a stress window."""
    weights = dict(portfolio.target_weights)
    with localcontext(Context(prec=65)):
        invested = portfolio.starting_cash_usd / (1 + portfolio.fee_basis_points_per_leg / 10000)
        entry = {s.symbol: s.adjusted_close for s in portfolio.ledger[0].sleeves}
        for mark in portfolio.ledger:
            sleeves = {s.symbol: s for s in mark.sleeves}
            if (sleeves.keys() != weights.keys() or len(sleeves) != len(mark.sleeves)
                    or any(not s.adjusted_close.is_finite() or s.adjusted_close <= 0
                           or not s.after_usd.is_finite() or s.after_usd < 0 for s in mark.sleeves)):
                raise ValueError("Invalid crisis holdings or prices")
            tolerance = mark.wealth_after_fees_usd * Decimal("1e-43")
            for symbol, s in sleeves.items():
                expected = invested * weights[symbol] * s.adjusted_close / entry[symbol]
                if abs(expected - s.after_usd) > tolerance:
                    raise ValueError("Crisis holdings differ from buy-and-hold positions")
            if abs(sum(s.after_usd for s in mark.sleeves) - mark.wealth_after_fees_usd) > tolerance:
                raise ValueError("Crisis contributions differ from portfolio wealth")


def _moves(ledger, first, last):
    start, end = ledger[first], ledger[last]
    amounts = {s.symbol: s.after_usd for s in start.sleeves}
    pieces = {s.symbol: (s.after_usd - amounts[s.symbol]) / start.wealth_after_fees_usd
              for s in end.sleeves}
    gain = end.wealth_after_fees_usd / start.wealth_after_fees_usd - 1
    if abs(sum(pieces.values()) - gain) > Decimal("1e-43") * max(1, abs(gain)):
        raise ValueError("Crisis contributions differ from portfolio wealth")
    return gain, pieces


def _interval(ledger, dates, first, last):
    # Measure drawdown only within the event, then follow that same peak to cutoff.
    values = [m.wealth_after_fees_usd for m in ledger]
    window = slice(first, last + 1)
    detail = drawdown_detail(dates[window], values[window])
    if detail:
        peak = dates.index(detail["peak"])
        high = values[peak]
        trough = dates.index(detail["trough"])
        _, detail["contributions"] = _moves(ledger, peak, trough)
        recovered = next((i for i in range(trough + 1, len(values)) if values[i] >= high), None)
        until = recovered if recovered is not None else len(values) - 1
        detail.update(recovery=dates[recovered] if recovered is not None else None,
                      days_from_trough=(dates[until] - dates[trough]).days,
                      sessions_from_trough=until - trough)
    # Holdings drift from study entry. Reinitializing at the start would change the experiment.
    gain, contributions = _moves(ledger, first, last)
    return dict(gain=gain, contributions=contributions, drawdown=detail)


def crisis_replay(portfolios: dict[str, PortfolioResult]) -> dict:
    """Descriptive only. The caller supplies the verified, buy-and-hold study paths."""
    if portfolios.keys() != WEIGHTS.keys():
        raise ValueError("Expected the four study portfolios")
    base = portfolios["candidate"]
    dates = [m.session for m in base.ledger]
    if len(dates) < 2 or dates[-1] <= dates[0]:
        raise ValueError("Expected ordered study closes")
    sessions = xnys(dates[0], dates[-1]).sessions_in_range(dates[0], dates[-1])
    if dates != [s.date() for s in sessions]:
        raise ValueError("Crisis replay requires complete XNYS sessions")
    for arm, p in portfolios.items():
        if (p.frequency is not Rebalance.BUY_AND_HOLD or p.snapshot_sha256 != base.snapshot_sha256
                or p.data_kind is not base.data_kind or p.starting_cash_usd != base.starting_cash_usd
                or p.fee_basis_points_per_leg != base.fee_basis_points_per_leg
                or dict(p.target_weights) != {k: Decimal(v) for k, v in WEIGHTS[arm].items()}
                or [m.session for m in p.ledger] != dates
                or any(not m.wealth_after_fees_usd.is_finite() or m.wealth_after_fees_usd <= 0
                       or m.action != ("entry" if i == 0 else "hold") for i, m in enumerate(p.ledger))):
            raise ValueError("Crisis replay requires aligned buy-and-hold study paths")
        _check_sleeves(p)
    windows = {name: (date.fromisoformat(a), date.fromisoformat(b))
               for name, (a, b) in STRESS_WINDOWS.items()}
    if base.data_kind is DataKind.SYNTHETIC:
        # Exercise the protocol windows when the invented path spans them all.
        if windows and all(a in dates and b in dates for a, b in windows.values()):
            windows = {f"Synthetic · {name}": span for name, span in windows.items()}
        else:
            windows = {"Synthetic example": (dates[0], dates[min(63, len(dates) - 1)])}
    result = {}
    with localcontext(Context(prec=50)):
        for name, (start, end) in windows.items():
            if start not in dates or end not in dates:
                result[name] = None
                continue
            first, last = dates.index(start), dates.index(end)
            result[name] = dict(start=start, end=end, cutoff=dates[-1], intervals=last - first,
                                portfolios={arm: _interval(p.ledger, dates, first, last)
                                            for arm, p in portfolios.items()})
    return result
