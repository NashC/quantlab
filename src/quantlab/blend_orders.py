"""P34 monthly equal-vote relative momentum and leave-one-horizon-out targets."""

from decimal import Context, Decimal as D, localcontext

from quantlab import dynamic_walk
from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require
from quantlab.portfolio import ordered_weights

HORIZONS = (105, 126, 147)
SCALE = 10**24


def _average(ballots):
    # Largest remainders absorb indivisible thirds. Break ties by ticker.
    # Unanimous votes (including BIL) always have zero remainder.
    units, remainder = {}, {}
    for symbol in sorted(UNIVERSE):
        votes = sum(row[symbol] > 0 for row in ballots)
        units[symbol], remainder[symbol] = divmod(votes * (SCALE // 5), len(ballots))
    extra = SCALE - sum(units.values())
    for symbol in sorted(units, key=lambda s: (-remainder[s], s))[:extra]:
        units[symbol] += 1
    weights = {s: D(n) / SCALE for s, n in units.items()}
    ordered_weights(weights)
    return weights


def build(grid):
    """Average targets before trading. Every fill uses only that month's votes."""
    days = [slot["fill_date"] for slot in dynamic_walk.schedule(dynamic_walk.sessions())]
    require(isinstance(grid, dict), "Expected P31 schedules")
    voters = {n: grid.get(f"relative_{n}") for n in HORIZONS}
    for schedule in voters.values():
        require(isinstance(schedule, dict) and schedule.keys() == set(days), "Missing relative schedule or fill")
        for row in schedule.values():
            require(isinstance(row, dict) and row.keys() == UNIVERSE.keys()
                    and all(isinstance(w, D) and w.is_finite() and w in (0, D(".2")) for w in row.values())
                    and row["BIL"] == D(".2") and sum(bool(w) for w in row.values()) == 5,
                    "Expected four relative picks and 20% BIL")
    with localcontext(Context(prec=50)):
        return {("blend" if omit is None else f"omit_{omit}"): {
            day: _average([schedule[day] for n, schedule in voters.items() if n != omit]) for day in days}
                for omit in (None, *HORIZONS)}
