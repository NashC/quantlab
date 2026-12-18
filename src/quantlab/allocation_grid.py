"""P25.2 monthly ETF/BIL allocations on the replayed P24 forecast calendar."""

from decimal import Context, Decimal as D, localcontext

from quantlab import strategy_account, strategy_walk
from quantlab.historian import require
from quantlab.research_engine import _amount
from quantlab.transfer_forecast import SYMBOLS

WEIGHTS = tuple(range(0, 81, 10))


def _targets(slots, predictions):
    require(isinstance(predictions, list) and len(predictions) == len(slots), "Incomplete P24 forecasts")
    targets = {"baseline": {}, "ewma": {}}
    with localcontext(Context(prec=50)):
        for slot, prediction in zip(slots, predictions, strict=True):
            require(isinstance(prediction, dict) and all(prediction.get(k) == v for k, v in slot.items()),
                    "Unexpected P24 forecast window or fill date")
            for key, orders in targets.items():
                sigma = _amount(prediction.get(key + "_vol"), computed=True)
                require(sigma >= 0, "Negative P24 volatility")
                target = min(D(".8"), D(".1") / sigma) if sigma else D(".8")
                weight = _amount(prediction.get(key + "_weight"), computed=True)
                require(weight == target.quantize(D("1e-12")), "Inconsistent P24 forecast weight")
                orders[slot["fill_date"]] = weight

        fills = [slot["fill_date"] for slot in slots]
        targets["passive"] = {fills[0]: D(".8")}
        for pct in WEIGHTS:
            targets[f"fixed_{pct}"] = dict.fromkeys(fills, D(pct) / 100)
    return targets


def evaluate(panel, symbol, predictions, slip):
    """Run twelve accounts at one P24 cost. The caller authenticates the P24 receipt."""
    require(symbol in SYMBOLS and isinstance(panel, dict) and set(panel) == {symbol, "BIL"},
            "Expected one transfer ETF and BIL")
    require(slip in ("0", "10"), "Expected 0 or 10 bp slippage")
    days = strategy_walk.sessions()
    require(all([row["date"] for row in rows] == days for rows in panel.values()),
            "Incomplete P24 allocation sessions")
    slots = strategy_walk.schedule(days, "volatility")
    # The shared account audits every fill, sleeve and cost against the supplied
    # orders and raw terms, including months with no turnover in the BIL-only case.
    return {key: strategy_account.ledger(panel, orders, symbol=symbol, fee_bp="5", slippage_bp=slip)
            for key, orders in _targets(slots, predictions).items()}
