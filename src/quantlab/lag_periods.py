"""P47.3 paired execution delays over the five fixed 2011–2025 windows."""

from decimal import Context, localcontext

from quantlab.friction_gaps import _cost
from quantlab.general_gaps import FULL, WINDOWS, _periods


def compare(baseline, delayed):
    """Delayed minus baseline. Positive loss means a deeper drawdown.

    Count strict growth improvements before rounding, excluding the full period.
    """
    with localcontext(Context(prec=100)):
        base, lag = _periods(baseline), _periods(delayed)
        return dict(
            growth_pp=str((lag[FULL]["cagr"] - base[FULL]["cagr"]) * 100),
            loss_pp=str((lag[FULL]["max_drawdown"] - base[FULL]["max_drawdown"]) * 100),
            cost_usd=str(_cost(delayed) - _cost(baseline)),
            wins=sum(lag[w]["cagr"] > base[w]["cagr"] for w in WINDOWS),
            windows=len(WINDOWS),
        )
