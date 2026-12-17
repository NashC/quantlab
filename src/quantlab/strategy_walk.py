"""P19 chronological evaluation. Only trailing, completed closes enter a decision."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from itertools import groupby

from quantlab import explore, strategy_account, strategy_audit, strategy_rules
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


def sessions():
    return explore.sessions_for(date(2015, 12, 31), date(2025, 12, 31))


def schedule(days, rule):
    """Freeze the same monthly fill calendar for both rules before reading prices."""
    require(rule in strategy_rules.LOOKBACK, "Unknown strategy")
    n = strategy_rules.LOOKBACK[rule]
    result = []
    for i, day in enumerate(days):
        if day < "2017-01-01" or (i and days[i - 1][:7] == day[:7]):
            continue
        require(i > n, "Insufficient pre-trial history")
        result.append(dict(window_start=days[i - n - 1], signal_date=days[i - 1], fill_date=day))
    return result


def policy(rule, source):
    days = sessions()
    fills = schedule(days, rule)
    folds = []
    scored = days[days.index(fills[0]["fill_date"]):]
    for year, rows in groupby(scored, lambda d: d[:4]):
        group = list(rows)
        folds.append(dict(year=int(year), first=group[0], last=group[-1]))
    return dict(schema=1, source_sha256=source, rule=rule, research_authorized=False,
                retrospective=True, price_basis="ex_date_reinvested", symbols=["SPY", "BIL"],
                calendar_sha256=digest(json_bytes(days)), start=days[0], through=days[-1],
                starting_cash_usd="10000", fee_bp="5", slippage_bp="0", terminal_sale=False,
                benchmark="buy_and_hold_80_SPY_20_BIL", spy_cap="0.8", residual="BIL",
                estimator=("positive_simple_return" if rule == "momentum" else
                           "min(cap, 0.10 / (sample_sd * sqrt(252))), cap at zero"),
                lookback=strategy_rules.LOOKBACK[rule], fills=fills,
                folds=folds)


def decisions(rows, plan):
    positions = {r["date"]: i for i, r in enumerate(rows)}
    choices = []
    for slot in plan["fills"]:
        first, last = positions[slot["window_start"]], positions[slot["signal_date"]]
        require(last - first == plan["lookback"] and positions[slot["fill_date"]] == last + 1,
                "Decision or fill calendar changed")
        # No pass-through of a full series, future closes or contemporaneous fill prices.
        levels = tuple(D(r["total_index"]) for r in rows[first:last + 1])
        statistic, weight = strategy_rules.signal(plan["rule"], levels)
        choices.append(dict(slot, statistic=str(statistic), spy_weight=str(weight)))
    return choices


def _summary(rows, previous):
    """Start each fold at the prior close, never re-enter or duplicate a return."""
    initial = D(previous["wealth_usd"]) if previous else D(10000)
    peak, loss = initial, D(0)
    for row in rows:
        wealth = D(row["wealth_usd"])
        peak = max(peak, wealth)
        loss = max(loss, 1 - wealth / peak)
    held = ([previous] if previous else []) + rows[:-1]
    exposure = sum(D(row["sleeves"]["SPY"]["weight"]) for row in held) / len(held)
    return dict(start=rows[0]["date"], through=rows[-1]["date"], ending_wealth_usd=str(wealth),
                total_return=str(wealth / initial - 1), max_drawdown=str(loss),
                turnover=str(sum(D(r["turnover"]) for r in rows)),
                cost_usd=str(sum(D(r["cost_usd"]) for r in rows)), mean_spy_weight=str(exposure))


def evaluate(panel, plan):
    """Execute precommitted monthly signals, keeping positions across year boundaries."""
    expected = policy(plan["rule"], plan["source_sha256"])
    require(json_bytes(expected) == json_bytes(plan), "Frozen strategy settings changed")
    days = sessions()
    require(set(panel) == {"SPY", "BIL"} and
            all([r["date"] for r in rows] == days for rows in panel.values()), "Incomplete trial sessions")
    choices = decisions(panel["SPY"], plan)
    targets = {c["fill_date"]: D(c["spy_weight"]) for c in choices}
    ledgers = dict(strategy=strategy_account.ledger(panel, targets),
                   benchmark=strategy_account.ledger(panel, {choices[0]["fill_date"]: D("0.8")}))
    with localcontext(Context(prec=50)):
        summary = {key: _summary(rows, None) for key, rows in ledgers.items()}
        folds = []
        for year in plan["folds"]:
            fold = dict(year=year["year"])
            for name, rows in ledgers.items():
                positions = {row["date"]: i for i, row in enumerate(rows)}
                lo, hi = positions[year["first"]], positions[year["last"]]
                fold[name] = _summary(rows[lo:hi + 1], rows[lo - 1] if lo else None)
            folds.append(fold)
        for key, metrics in summary.items():
            compound = D(1)
            for fold in folds:
                compound *= 1 + D(fold[key]["total_return"])
            require(abs(compound - 1 - D(metrics["total_return"])) < D("1e-40"), "Fold reconciliation failed")
    result = dict(rule=plan["rule"], source_sha256=plan["source_sha256"], decisions=choices,
                  ledgers=ledgers, folds=folds, summary=summary)
    strategy_audit.verify(panel, result)
    return result
