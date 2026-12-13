"""Shared synthetic execution assumptions for stress and refit simulations."""

from decimal import Decimal as D

CASH = D(100000)
PASSIVE = dict(SPY=D(".8"), IEF=D(0), BIL=D(".2"))


def _costs(commission, slippage, spy, ief, bil):
    return dict(commission_bps=D(commission), slippage_bps=D(slippage),
                half_spread_bps=dict(SPY=D(spy), IEF=D(ief), BIL=D(bil)))


COSTS = {
    "free": _costs(0, 0, 0, 0, 0),
    "base": _costs("0.2", 1, "0.5", 1, "0.5"),
    "wide": _costs(1, 5, 3, 6, 2),
}
