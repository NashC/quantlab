"""Independent P46 calendar, order and midpoint checks."""
from fractions import Fraction as F
from itertools import product

from quantlab.historian import require


def calendar(targets):
    from quantlab.history_accounts import sessions
    from quantlab.quote_coverage import SYMBOLS
    months = {}
    for day in sessions():
        if day >= "2011-01-01":
            months.setdefault(day[:7], day)
    expected = set(product(SYMBOLS, months.values()))
    require(len(months) == 180 and len(targets) == len(expected)
            and {(t["symbol"], t["session"]) for t in targets} == expected,
            "Incomplete P45 history")


def verify(targets, observations, portfolios):
    selected = {(r["symbol"], r["session"]): r for r in observations}
    require(len(selected) == len(observations), "Duplicate pilot quote")
    for name, stats in portfolios.items():
        trades = {(r["symbol"], r["session"]): abs(F(r["orders"][name]))
                  for r in targets if name in r["orders"]}
        pilot = trades.keys() & selected.keys()
        recent = {k for k in trades if int(k[1][:4]) >= 2016}
        matched = {k for k in pilot if selected[k]["state"] == "MATCHED"}
        for keys, count, dollars in ((trades, "orders", "gross"), (recent, "eligible", "since_2016"),
                                     (pilot, "pilot", "requested"), (matched, "matched", "covered")):
            require(stats[count] == len(keys) and
                    abs(F(stats[dollars]) - sum(trades[k] for k in keys)) < F("1e-40"),
                    "Pilot exposure mismatch")
        if not matched:
            require(stats["half_spread_bp"] is None, "Missing spread must stay unknown")
            continue
        cost = F(0)
        for key in matched:
            obs = selected[key]
            mid = (F(obs["ask"]) + F(obs["bid"])) / 2
            cost += trades[key] * (F(obs["ask"]) / mid - 1)
        expected = 10000 * cost / sum(trades[k] for k in matched)
        require(abs(F(stats["half_spread_bp"]) - expected) < F("1e-40"), "Pilot half spread mismatch")
