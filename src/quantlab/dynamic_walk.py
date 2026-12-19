"""P30.4 Prior-close monthly decisions, next-close fills and continuous annual folds."""

from datetime import date
from itertools import pairwise
from math import prod
from decimal import Context, Decimal as D, localcontext

from quantlab import equity_mix, explore, history_accounts, history_metrics, history_periods, research_engine
from quantlab.codec import digest, json_bytes
from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require
from quantlab.research_actions import growth
from quantlab.strategy_audit import _estimate, _same
from quantlab.portfolio import Rebalance, _account_marks, ordered_weights

RULES = {"trend": (126, 63), "volatility": (63, 21), "relative": (126, 63)}
SHARED = ("spy_80", "spy_60", "equal", "passive")
METHODS = {f"{rule}_{n}": (rule, n) for rule, windows in RULES.items() for n in windows}
NAMES = (*METHODS, *SHARED, "bills_40")


def sessions():
    return explore.sessions_for(date(2007, 6, 1), date(2025, 12, 31))


def controls():
    fixed = equity_mix.targets()
    targets = {name: fixed[name] for name in SHARED}
    targets["bills_40"] = dict(dict.fromkeys(UNIVERSE, "0"), SPY="0.6", BIL="0.4")
    return targets


def schedule(days):
    require(days == sessions(), "Unexpected signal calendar")
    slots = [dict(signal_date=days[i-1], fill_date=day,
                  starts={str(n): days[i-1-n] for n in (21, 63, 126)})
             for i, day in enumerate(days) if day >= "2008" and days[i-1][:7] != day[:7]]
    require(len(slots) == 216 and slots[0]["signal_date"] == "2007-12-31", "Missing monthly signals")
    return slots


def decisions(panel, days, slots):
    from quantlab import dynamic_relative, dynamic_trend, dynamic_volatility

    require(slots == schedule(days) and panel.keys() == UNIVERSE.keys(), "Changed P30 signal schedule or funds")
    for series in panel.values():
        require([r["date"] for r in series] == days, "Signal date mismatch")
        research_engine.validate_rows(series)
    functions = dict(trend=dynamic_trend.signal, volatility=dynamic_volatility.signal, relative=dynamic_relative.signal)
    positions = {day: i for i, day in enumerate(days)}
    result = []
    for slot in slots:
        end = positions[slot["fill_date"]]
        choices = {}
        for name, (rule, n) in METHODS.items():
            # Only the completed trailing closes enter each rule. Never give it a fill price.
            window = {s: series[end-1-n:end] for s, series in panel.items()}
            choices[name] = functions[rule](window, n)
        result.append(dict(slot, choices=choices))
    audit_signals(panel, result)
    return result


def audit_signals(panel, choices):
    """Rebuild monthly decision boundaries and statistics without using the signal slices."""
    days = sessions()
    ends = [i for i, (a, b) in enumerate(pairwise(days)) if a[:7] != b[:7] and b >= "2008"]
    factors = {s: [growth(D(a["close"]), D(b["close"]), D(b["cash"]), D(b["split"]))
                   for a, b in pairwise(rows)] for s, rows in panel.items() if s != "BIL"}
    with localcontext(Context(prec=80)):
        for i, item in zip(ends, choices, strict=True):
            require((item["signal_date"], item["fill_date"]) == (days[i], days[i+1]), "Wrong decision close")
            for key, (rule, n) in METHODS.items():
                decision = item["choices"][key]
                # Factor j describes the interval from close j to j + 1.
                if rule == "relative":
                    for symbol, series in factors.items():
                        score = round((prod(series[i-n:i]) - 1) * 10**12)
                        require(D(decision["scores"][symbol]) * 10**12 == score, "Wrong trailing rank score")
                else:
                    kind = "momentum" if rule == "trend" else rule
                    statistic, weight = _estimate(kind, factors["SPY"][i-n:i])
                    _same(decision["statistic"], statistic, "decision statistic")
                    require(D(decision["weights"]["SPY"]) == weight, "Wrong decision weight")


def _orders(choices, days):
    orders = {k: {} for k in METHODS}
    # Locate fills independently on the scored interval, with no 2007 account exposure.
    fills = [d for i, d in enumerate(days) if not i or d[:7] != days[i-1][:7]]
    full = sessions()
    positions = {d: i for i, d in enumerate(full)}
    require(len(choices) == len(fills) == 216, "Incomplete P30 order book")
    for day, item in zip(fills, choices, strict=True):
        i = positions[day]
        require(item["fill_date"] == day and item["signal_date"] == full[i-1]
                and item["choices"].keys() == METHODS.keys(), "Incorrect monthly order")
        for key, (rule, n) in METHODS.items():
            choice = item["choices"][key]
            require(item["starts"][str(n)] == full[i-1-n] and choice["weights"].keys() == UNIVERSE.keys(),
                    "Incorrect lookback or sleeves")
            w = {s: research_engine._amount(v, computed=True) for s, v in choice["weights"].items()}
            ordered_weights(w)
            require(w["BIL"] >= D(".2"), "Insufficient bill reserve")
            if rule == "relative":
                scores = choice["scores"]
                require(scores.keys() == UNIVERSE.keys() - {"BIL"}, "Incomplete ranking")
                best = sorted(scores, key=lambda s: (-D(scores[s]), s))[:4]
                require(choice["selected"] == best and all(w[s] == (D(".2") if s in best or s == "BIL" else 0)
                                                          for s in w), "Incorrect relative portfolio")
            else:
                value = D(choice["statistic"])
                if rule == "trend":
                    expected = D(".8") if value > 0 else D(0)
                else:
                    require(value >= 0, "Negative risk estimate")
                    expected = min(D(".8"), D(".1") / value).quantize(D("1e-12")) if value else D(".8")
                require(w["SPY"] == expected and w["BIL"] == 1 - expected, "Wrong SPY allocation")
            orders[key][day] = w
    return orders


def evaluate(panel, choices, slip, source):
    """Price each cost case on P29's exact 2008 opening baseline. Match four prior accounts."""
    days = history_accounts.sessions()
    require(slip in ("0", "10") and source["cost_bp"] == 5 + int(slip)
            and panel.keys() == UNIVERSE.keys(), "Unexpected P30 costs or funds")
    symbols = tuple(sorted(panel))
    dates, inputs = research_engine._inputs(panel, symbols)
    require([d.isoformat() for d in dates] == days, "Incorrect scoring calendar")
    with localcontext(Context(prec=50)):
        orders = _orders(choices, days)
        fixed = controls()
        config = dict(starting_cash_usd="10000", fee_bp="5", slippage_bp=slip)
        ledgers = {}
        for key in NAMES:
            mandate = orders.get(key)
            initial = mandate[days[0]] if mandate else {s: D(v) for s, v in fixed[key].items()}
            fills = {date.fromisoformat(d): ordered_weights(w)[1] for d, w in mandate.items()} if mandate else None
            freq = Rebalance.BUY_AND_HOLD if key == "passive" else Rebalance.MONTHLY
            marks, _ = _account_marks(inputs, symbols, ordered_weights(initial)[1], freq, D(10000),
                                      D(5) + D(slip), fill_targets=fills)
            rows = [research_engine._entry(m, D(".0005"), D(slip)/10000) for m in marks]
            del marks
            spec = dict(weights=initial, frequency=freq.value)
            research_engine._audit_ledger(panel, config, spec, rows, fill_weights=mandate)
            ledgers[key] = rows
    case = history_metrics.measure(ledgers, slip, days)
    periods = history_periods.measure(ledgers, days)
    for name, account in case["accounts"].items():
        rows = ledgers.pop(name)
        history_periods.audit_summary(account, periods[name])
        account["periods"] = periods[name]
        require(account["ledger_sha256"] == digest(json_bytes(rows)), "Ledger digest mismatch")
        if name in SHARED:
            require(json_bytes(account) == json_bytes(source["accounts"][name]), f"P29 mismatch for {name}")
        # Prior closing positions earned the next interval. Exclude the unearned terminal position.
        with localcontext(Context(prec=60)):
            for symbol in ("BIL", "SPY"):
                weight = sum(D(row["sleeves"][symbol]["weight"]) for row in rows[:-1]) / (len(rows)-1)
                balances = sum(D(r["sleeves"][symbol]["after_usd"]) / D(r["wealth_usd"]) for r in rows[:-1])
                _same(weight, balances / (len(rows)-1), "earned exposure")
                account["mean_" + symbol.lower()] = str(weight)
    return case
