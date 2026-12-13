"""Local loss and recovery inside fixed stress windows of an existing study."""

from datetime import date
from decimal import Context, Decimal, localcontext

from quantlab.calendar import xnys
from quantlab.contracts import DataKind
from quantlab.diagnostics import drawdown_detail
from quantlab.portfolio import PortfolioResult, Rebalance
from quantlab.study_registration import STRESS_WINDOWS, WEIGHTS


def _interval(ledger, dates, first, last):
    # Measure drawdown only within the event, then follow that same peak to cutoff.
    values = [m.wealth_after_fees_usd for m in ledger]
    window = slice(first, last + 1)
    detail = drawdown_detail(dates[window], values[window])
    if detail:
        high = values[dates.index(detail["peak"])]
        trough = dates.index(detail["trough"])
        recovered = next((i for i in range(trough + 1, len(values)) if values[i] >= high), None)
        until = recovered if recovered is not None else len(values) - 1
        detail.update(recovery=dates[recovered] if recovered is not None else None,
                      days_from_trough=(dates[until] - dates[trough]).days,
                      sessions_from_trough=until - trough)
    # Holdings drift from study entry. Reinitializing at the start would change the experiment.
    def holdings(i):
        return {s.symbol: s.after_usd for s in ledger[i].sleeves}

    start, end = holdings(first), holdings(last)
    if start.keys() != end.keys():
        raise ValueError("Different holdings across the crisis interval")
    contributions = {s: (end[s] - start[s]) / values[first] for s in start}
    gain = values[last] / values[first] - 1
    if abs(sum(contributions.values()) - gain) > Decimal("1e-43") * max(1, abs(gain)):
        raise ValueError("Crisis contributions differ from portfolio wealth")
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
    windows = {name: (date.fromisoformat(a), date.fromisoformat(b))
               for name, (a, b) in STRESS_WINDOWS.items()}
    if base.data_kind is DataKind.SYNTHETIC:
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
