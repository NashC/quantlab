"""P28 fixed equity allocations. The grid has no price or outcome inputs."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction

from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require
from quantlab.research_engine import _amount

EQUITIES = ("EEM", "EFA", "IWM", "SPY", "VNQ")
DIVERSIFIERS = ("AGG", "DBC", "GLD", "LQD", "TIP", "TLT")
LEVELS = (40, 50, 60, 70, 80)
_RISKY = tuple(sorted(EQUITIES + DIVERSIFIERS))


def _split(symbols, amount):
    # The first alphabetical fund absorbs only its own sleeve's rounding.
    if not amount:
        return dict.fromkeys(symbols, "0")
    portion = (amount / len(symbols)).quantize(D("1e-14"))
    weights = dict.fromkeys(symbols, format(portion, "f"))
    weights[symbols[0]] = format(amount - (len(symbols) - 1) * portion, "f")
    return weights


def targets():
    """Include explicit zeroes. Preserve P27's exact decimal encodings for replay."""
    grid = {}
    with localcontext(Context(prec=50)):
        for style in ("spy", "broad"):
            for percent in LEVELS:
                equity = D(percent) / 100
                stocks = (_split(EQUITIES, equity) if style == "broad"
                          else dict(dict.fromkeys(EQUITIES, "0"), SPY=str(equity)))
                rest = _split(DIVERSIFIERS, D(".8") - equity)
                grid[f"{style}_{percent}"] = dict(stocks, **rest, BIL="0.2")
        grid["equal"] = dict(_split(_RISKY, D(".8")), BIL="0.20")
        grid["passive"] = grid["spy_80"].copy()
    verify(grid)
    return grid


def _check_group(weights, symbols, total):
    # Exact rational arithmetic independent of the generating Decimal context.
    share = round(total / len(symbols), 14)
    require(sum(weights[s] for s in symbols) == total and all(
        weights[s] == share for s in symbols if s != min(symbols)), "Incorrect P28 group allocation")


def verify(targets):
    """Audit the whole grid, including the reserve, inactive sleeves and controls."""
    names = {f"{style}_{level}" for style in ("spy", "broad") for level in range(40, 81, 10)}
    require(isinstance(targets, dict) and targets.keys() == names | {"equal", "passive"},
            "Expected all twelve P28 mandates")
    require(set(UNIVERSE) == {*_RISKY, "BIL"}, "P27 universe changed")
    for key, target in targets.items():
        require(isinstance(target, dict) and target.keys() == UNIVERSE.keys(), "Incomplete P28 ETF universe")
        weights = {s: Fraction(_amount(value)) for s, value in target.items()}
        require(weights["BIL"] == Fraction(1, 5) and sum(weights.values()) == 1, "Incorrect P28 reserve or total")
        if key == "equal":
            _check_group(weights, _RISKY, Fraction(4, 5))
            continue
        percent = 80 if key == "passive" else int(key.split("_")[1])
        if key.startswith("broad_"):
            _check_group(weights, EQUITIES, Fraction(percent, 100))
        else:
            require(weights["SPY"] == Fraction(percent, 100) and all(
                weights[s] == 0 for s in EQUITIES if s != "SPY"), "Incorrect SPY-only allocation")
        _check_group(weights, DIVERSIFIERS, Fraction(80 - percent, 100))
