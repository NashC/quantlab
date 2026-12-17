"""P20 fixed one-change-at-a-time trials with a common opening and ending close."""

from decimal import Decimal

from quantlab import strategy_rules, strategy_walk
from quantlab.historian import require


def cases(rule):
    """All variants share the original warm-up. No post-2016 lookback selection."""
    require(isinstance(rule, str) and rule in strategy_rules.LOOKBACK, "Unknown robustness rule")
    base = dict(lookback=strategy_rules.LOOKBACK[rule], frequency="monthly", delay=0,
                fee_bp="5", slippage_bp="0")
    # 252 intervals precede the first signal. A longer momentum lookback
    # would change both the data requirements and the evaluation period.
    windows = {"short": 126, "medium": 189} if rule == "momentum" else {"short": 42, "long": 126}
    return {
        "base": base,
        **{key: dict(base, lookback=n) for key, n in windows.items()},
        "quarterly": dict(base, frequency="quarterly"),
        "delay": dict(base, delay=1),
        "cost": dict(base, slippage_bp="10"),
        "combined": dict(base, delay=1, slippage_bp="10"),
    }


def targets(panel, rule, settings):
    """Choose weights from trailing SPY levels in a previously screened panel.

    The opening close is common to both accounts and every variant. A delay
    shifts subsequent trades one extra session without updating their signals.
    A close after the panel's final session is never a scheduled baseline fill.
    Reject any scheduled trade that the added delay would push past that end.
    """
    variants = cases(rule)
    require(isinstance(settings, dict) and settings in variants.values()
            and all(type(settings[k]) is type(v) for k, v in variants["base"].items()),
            "Expected a fixed robustness case")
    days = strategy_walk.sessions()
    require(set(panel) == {"SPY", "BIL"} and all([r["date"] for r in rows] == days for rows in panel.values()),
            "Incomplete robustness panel")
    lookback = settings["lookback"]
    orders = {}
    for i, day in enumerate(days):
        if day < "2017-01-01" or (i and days[i - 1][:7] == day[:7]):
            continue
        if settings["frequency"] == "quarterly" and day[5:7] not in ("01", "04", "07", "10"):
            continue
        require(i > lookback, "Insufficient robustness warm-up")
        fill = i + settings["delay"] if orders else i
        require(fill < len(days), "Delayed order falls outside the evaluation period")
        levels = tuple(Decimal(r["total_index"]) for r in panel["SPY"][i - lookback - 1:i])
        _, weight = strategy_rules.signal(rule, levels, lookback=lookback)
        orders[days[fill]] = weight
    require(orders, "No scheduled fills")
    return orders
