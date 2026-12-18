"""P22 offline execution of paired SPY forecasts on the original P19 dates."""

from decimal import Context, Decimal as D, localcontext
from itertools import groupby, pairwise

from quantlab import forecast_audit, research_engine, robust_matrix, strategy_account, strategy_audit, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


def _targets(predictions, decisions):
    """Tie both forecasts to the P19 windows and check the independent EWMA sizing."""
    require(isinstance(predictions, list) and len(predictions) == len(decisions) > 0,
            "Incomplete forecast orders")
    baseline, ewma = {}, {}
    with localcontext(Context(prec=50)):
        for row, choice in zip(predictions, decisions, strict=True):
            require(isinstance(row, dict) and all(row.get(k) == choice[k] for k in
                    ("window_start", "signal_date", "fill_date")), "Forecast dates differ from P19")
            require(row.get("baseline_vol") == choice["statistic"]
                    and row.get("baseline_weight") == choice["spy_weight"], "Forecast baseline differs from P19")
            sigma = research_engine._amount(row.get("ewma_vol"), computed=True)
            weight = research_engine._amount(row.get("ewma_weight"), computed=True)
            require(sigma >= 0, "Negative EWMA volatility")
            target = min(D(".8"), D(".10") / sigma) if sigma else D(".8")
            require(weight == target.quantize(D("1e-12")), "Incorrect EWMA weight")
            day = choice["fill_date"]
            baseline[day], ewma[day] = D(choice["spy_weight"]), weight
    return dict(baseline=baseline, ewma=ewma, passive={decisions[0]["fill_date"]: D(".8")})


def _measure(rows, previous, cost):
    metrics = robust_matrix._measure(rows, previous, cost)
    # Risk sizing concerns the SPY contribution alone. The old holdings earn
    # the interval ending at a fill, including across the calendar-year boundary.
    path = [previous, *rows] if previous else rows
    with localcontext(Context(prec=50)):
        spy = [r["sleeves"]["SPY"] for r in path]
        returns = [D(a["weight"]) * (D(b["total_index"]) / D(a["total_index"]) - 1)
                   for a, b in pairwise(spy)]
        sigma = research_engine._volatility(returns)
        require(sigma is not None, "Insufficient SPY risk intervals")
        forecast_audit.verify_sleeve(path, sigma)
        return dict(metrics, spy_sleeve_vol=str(sigma))


def _report(key, rows, settings):
    cost = D(settings["fee_bp"]) + D(settings["slippage_bp"])
    summary = _measure(rows, None, cost)
    folds = []
    previous = None
    growth = D(1)
    for _, group in groupby(rows, lambda r: r["date"][:4]):
        part = list(group)
        fold = _measure(part, previous, cost)
        growth *= 1 + D(fold["total_return"])
        folds.append(fold)
        previous = part[-1]
    strategy_audit._same(summary["total_return"], growth - 1, "annual compounding")
    return dict(key=key, **settings, summary=summary, folds=folds, ledger_sha256=digest(json_bytes(rows)))


def _check_pair(ordinary, stressed):
    """Proportional execution costs scale balances without changing subsequent drift."""
    for a, b in zip(ordinary, stressed, strict=True):
        require(D(b["wealth_usd"]) < D(a["wealth_usd"]), "Slippage did not reduce wealth")
        strategy_audit._same(b["gross_return"], D(a["gross_return"]), "cost-only gross return")
        for symbol in ("SPY", "BIL"):
            strategy_audit._same(b["sleeves"][symbol]["weight"], D(a["sleeves"][symbol]["weight"]),
                                 "cost-only exposure")


def compare(panel, predictions, reference):
    return dict(rows=compare_ledgers(panel, predictions, reference)[0])


def compare_ledgers(panel, predictions, reference):
    """Reproduce the P19 accounts, then vary only the estimator and execution cost."""
    require(isinstance(reference, dict) and reference.get("rule") == "volatility",
            "Expected the P19 volatility trial")
    plan = strategy_walk.policy("volatility", reference.get("source_sha256"))
    original = strategy_walk.evaluate(panel, plan)
    require(all(reference.get(k) == v for k, v in original.items()), "Original P19 volatility trial differs")
    targets = _targets(predictions, original["decisions"])
    dates = [r["date"] for r in original["ledgers"]["strategy"]]
    ordinary = dict(baseline=original["ledgers"]["strategy"],
                    ewma=strategy_account.ledger(panel, targets["ewma"]),
                    passive=original["ledgers"]["benchmark"])
    results, ledgers = [], {}
    with localcontext(Context(prec=80)):
        for slip in ("0", "10"):
            settings = dict(fee_bp="5", slippage_bp=slip)
            for key, orders in targets.items():
                rows = ordinary[key] if slip == "0" else strategy_account.ledger(panel, orders, **settings)
                require([r["date"] for r in rows] == dates, "Unmatched portfolio sessions")
                robust_matrix._check_fills(rows, orders, settings)
                if slip != "0":
                    _check_pair(ordinary[key], rows)
                ledgers[key, slip] = rows
                results.append(_report(key, rows, settings))
    return results, ledgers
