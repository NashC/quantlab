"""Independent checks for P16 QQQ/BIL and P18 matched studies. No simulator calls."""

from datetime import date
from decimal import Context, Decimal as D, DecimalException, localcontext
from fractions import Fraction
from itertools import accumulate, pairwise
from statistics import median

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes

_START, _END = "2015-12-31", "2025-12-31"
_WEIGHTS = {"QQQ": D("0.8"), "BIL": D("0.2")}
_CASH, _RATE = D(10000), D("0.0005")
_TOLERANCE = D("1e-38")  # absolute, on 50-digit published amounts and ratios


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _match(actual, expected, where):
    """Compare every field, allowing only publication noise in computed amounts."""
    if isinstance(expected, dict):
        _require(isinstance(actual, dict) and actual.keys() == expected.keys(), f"{where}: unexpected fields")
        for k, value in expected.items():
            _match(actual[k], value, f"{where} {k}")
    elif isinstance(expected, D):
        _require(isinstance(actual, str) and len(actual) <= 100, f"{where}: invalid amount")
        try:
            value = D(actual)
            ok = value.is_finite() and str(value) == actual and abs(value - expected) <= _TOLERANCE
        except DecimalException:
            ok = False
        _require(ok, f"{where}: amount mismatch")
    else:
        _require(type(actual) is type(expected) and actual == expected, f"{where}: mismatch")


def _positive(text, where):
    _require(isinstance(text, str) and len(text) <= 100, f"{where}: expected source decimal text")
    try:
        number = D(text)
    except (DecimalException, TypeError, ValueError) as exc:
        raise ValueError(f"{where}: invalid number") from exc
    _require(number.is_finite() and number > 0, f"{where}: expected positive number")
    return number


def _source(history, days, review):
    """Read source events independently. At entry we own no qualifying shares."""
    symbol = history["code"]
    prices, dividends, splits = {}, {}, {}
    for bar in history["prices"]:
        day = bar["session"]
        if days[0] <= day <= days[-1]:
            _require(day not in prices, f"{symbol} {day}: duplicate price")
            prices[day] = _positive(bar["close_price"], f"{symbol} {day}")
    missing = set(days).symmetric_difference(prices)
    if missing:
        raise ValueError(f"{symbol} {min(missing)}: session coverage mismatch")
    for kind, events in (("distributions", dividends), ("splits", splits)):
        for row in history[kind]:
            day = row["ex_date"]
            if not days[0] < day <= days[-1]:
                continue
            where = f"{symbol} {day}"
            _require(day in prices and day not in dividends and day not in splits,
                     f"{where}: ambiguous or off-calendar event")
            if kind == "distributions":
                _require(row["currency"] == "USD", f"{where}: expected USD distribution")
                events[day] = _positive(row["original_amount"], where)
            else:
                parts = row["terms"].split("/")
                _require(len(parts) == 2, f"{where}: invalid split ratio")
                events[day] = _positive(parts[0], where) / _positive(parts[1], where)
    _require(review["action_counts"] == dict(distributions=len(dividends), splits=len(splits)),
             f"{symbol}: action counts differ")
    return prices, dividends, splits


def _invest(gross, marked, weights, rate=_RATE):
    # Fixed-point iteration on the cash left after both trade legs. The update
    # contracts by the fee rate, independent of which sleeve is sold.
    net = gross
    for _ in range(100):
        targets = {s: w * net for s, w in weights.items()}
        cost = rate * sum(abs(targets[s] - marked[s]) for s in targets)
        if abs(gross - cost - net) < D("1e-60"):
            return targets
        net = gross - cost
    raise ValueError("Post-trade wealth did not converge")


def _ledger(mode, entries, days, closes, source, weights, *, cash=_CASH, rate=_RATE):
    _require(len(entries) == len(days), f"{mode}: ledger length mismatch")
    shares = dict.fromkeys(weights, D(0))
    unit = {s: 1 / source[s][0][days[0]] for s in shares}
    path = []
    peak = previous = cash
    fees = turnover = D(0)
    resets = 0
    for i, (day, row) in enumerate(zip(days, entries, strict=True)):
        new_month = i > 0 and days[i-1][:7] != day[:7]
        rebalance = new_month and (mode == "monthly"
            or mode in ("reset", "quarterly") and day[5:7] in ("01","04","07","10")
            or mode == "annual" and day[5:7] == "01")
        resets += int(rebalance)
        marked = {}
        for s, (prices, dividends, splits) in source.items():
            # Hold actual fractional shares and a separate one-dollar reference.
            multiplier = splits.get(day, 1) * (1 + dividends.get(day, D(0)) / prices[day])
            shares[s] *= multiplier
            unit[s] *= multiplier
            marked[s] = shares[s] * prices[day]
        gross = sum(marked.values()) if i else cash
        after = _invest(gross, marked, weights, rate) if not i or rebalance else marked
        net = sum(after.values())
        peak = max(peak, net)
        sleeves = {}
        for s in shares:
            price = source[s][0][day]
            if not i or rebalance:
                shares[s] = after[s] / price
            sleeves[s] = dict(close=price, total_index=unit[s] * price, marked_usd=marked[s],
                              trade_usd=after[s] - marked[s], after_usd=after[s], weight=after[s] / net)
        traded = sum(abs(s["trade_usd"]) for s in sleeves.values())
        cost = traded * rate
        fees += cost
        turnover += traded / gross
        expected = dict(date=day, close_utc=closes[i], action="entry" if not i else "rebalance" if rebalance else "hold",
                        sleeves=sleeves, gross_return=gross / previous - 1, net_return=net / previous - 1,
                        wealth_before_costs_usd=gross, wealth_usd=net, cost_usd=cost, fees_usd=cost,
                        slippage_usd=D(0), traded_usd=traded, turnover=traded / gross, drawdown=1 - net / peak)
        _match(row, expected, f"{mode} {day}")
        path.append(net)
        previous = net
    return path, resets, fees, turnover, {s: after[s] / net for s in shares}


def _drawdown(days, path):
    values = [_CASH, *path]
    labels = ["initial_cash", *days]
    peaks = list(accumulate(values, max))
    losses = [1 - x / peak for x, peak in zip(values, peaks, strict=True)]
    trough = losses.index(max(losses))
    if not losses[trough]:
        return None
    peak = max(i for i in range(trough) if values[i] == peaks[trough])
    recovery = next((labels[i] for i in range(trough + 1, len(values)) if values[i] >= peaks[trough]), None)
    elapsed = date.fromisoformat(recovery or days[-1]) - date.fromisoformat(labels[trough])
    return dict(peak=labels[peak], trough=labels[trough], loss=losses[trough],
                recovery=recovery, days_from_trough=elapsed.days)


def _volatility(series):
    if len(series) < 2:
        return None
    n = len(series)
    mean = sum(series) / n
    return (sum((x - mean) ** 2 for x in series) * 252 / (n - 1)).sqrt()


def _rolling(days, ledger, benchmark):
    # Window ranks and exact ties are defined on the recorded balances, each
    # of which has already been checked against the share account.
    def returns(entries):
        values = [Fraction(row["wealth_usd"]) for row in entries]
        return [values[i + 252] / values[i] - 1 for i in range(len(values) - 252)]

    def amount(value):
        return D(value.numerator) / value.denominator

    own, ref = returns(ledger), returns(benchmark)
    if not own:
        return None
    diff = [x - y for x, y in zip(own, ref, strict=True)]
    worst, relative = own.index(min(own)), diff.index(min(diff))
    wins = sum(x > 0 for x in diff)
    return dict(windows=len(own), wins=wins, ties=diff.count(0), losses=sum(x < 0 for x in diff),
                win_rate=D(wins) / len(own), median_return=amount(median(own)), worst_return=amount(own[worst]),
                worst_start=days[worst], worst_end=days[worst + 252], benchmark_same_window=amount(ref[worst]),
                median_excess_return=amount(median(diff)), worst_excess_return=amount(diff[relative]),
                worst_excess_start=days[relative], worst_excess_end=days[relative + 252],
                portfolio_at_worst_excess=amount(own[relative]), benchmark_at_worst_excess=amount(ref[relative]))


def _verify(dataset, receipt):
    _require(dataset["research_authorized"] is False and receipt["research_authorized"] is False
             and receipt["state"] == "EXPLORATORY" and type(receipt["schema"]) is int and receipt["schema"] == 1
             and type(dataset["dataset_version"]) is int and dataset["dataset_version"] == 2
             and dataset["scope"] == ["US:BIL", "US:QQQ"]
             and dataset["checkpoint"] == receipt["checkpoint"], "Expected matching exploratory P16 inputs")
    _require((receipt["start"], receipt["through"], receipt["calendar"]) == (_START, _END, "XNYS"),
             "Expected the fixed P16 calendar and dates")
    weights = {s: str(x) for s, x in _WEIGHTS.items()}
    config = dict(schema=1, starting_cash_usd="10000", fee_bp="5", slippage_bp="0", benchmark="hold",
                  rolling_sessions=252, stress=[], portfolios={
                      "hold": dict(weights=weights, frequency="buy_and_hold"),
                      "reset": dict(weights=weights, frequency="quarterly")})
    _match(receipt["config"], config, "P16 configuration")
    start, end = date.fromisoformat(_START), date.fromisoformat(_END)
    calendar = xnys(start, end)
    stamps = calendar.sessions_in_range(start, end)
    days = [s.date().isoformat() for s in stamps]
    closes = [calendar.session_close(s).isoformat() for s in stamps]
    _require(receipt["expected_sessions"] == len(days) == 2515 and receipt["common_sessions"] == days,
             "Incomplete P16 calendar")
    _require(sorted(receipt["instruments"]) == dataset["scope"] and len(dataset["histories"]) == 2,
             "Expected only QQQ and BIL")
    source = {}
    for history in dataset["histories"]:
        s = history["code"]
        review = receipt["instruments"][f"US:{s}"]
        _require(s in _WEIGHTS and s not in source and history["market"] == "US"
                 and history["listing"] == review["listing"] and not review["blockers"],
                 f"{s}: invalid instrument or blocked receipt")
        source[s] = _source(history, days, review)
    _require(source["BIL"][2] == {"2017-11-30": D("0.5")} and not source["QQQ"][2],
             "Expected the 2017-11-30 BIL reverse split")
    return _accounts(dataset, receipt, days, closes, source, {"hold": _WEIGHTS, "reset": _WEIGHTS})


def _accounts(dataset, receipt, days, closes, source, accounts):
    """Rebuild shares from raw events, including each account's zero-weight sleeves."""
    start, end = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    benchmark = next(iter(accounts))
    result = receipt["result"]
    ledgers, summaries = result["ledgers"], result["summary"]
    _require(set(result) == {"ledgers", "summary"} and set(ledgers) == set(summaries) == set(accounts),
             "Unexpected comparison fields")
    hashes, portfolios = {}, {}
    for mode, weights in accounts.items():
        ledger = ledgers[mode]
        path, resets, fees, turnover, closing = _ledger(mode, ledger, days, closes, source, weights)
        _require(resets == (40 if mode == "reset" else 0), f"{mode}: unexpected rebalance count")
        hashes[mode] = digest(json_bytes(ledger))
        drawdown = _drawdown(days, path)
        daily = [y / x - 1 for x, y in pairwise(path)]
        if mode == benchmark:
            reference, final = daily, path[-1]
        active = [x - y for x, y in zip(daily, reference, strict=True)]
        metrics = dict(sessions=len(days), ending_wealth_usd=path[-1], total_return=path[-1] / _CASH - 1,
                       cagr=(path[-1] / _CASH) ** (D("365.25") / (end - start).days) - 1,
                       annualized_volatility=_volatility(daily), excess_return=(path[-1] - final) / _CASH,
                       annualized_tracking_error=_volatility(active),
                       max_drawdown=drawdown["loss"] if drawdown else D(0), drawdown=drawdown,
                       turnover=turnover, cost_usd=fees, fees_usd=fees, slippage_usd=D(0),
                       closing_weights=closing, rolling=_rolling(days, ledger, ledgers[benchmark]),
                       stress={}, ledger_sha256=hashes[mode])
        _match(summaries[mode], metrics, f"{mode} summary")
        portfolios[mode] = {k: summaries[mode][k] for k in
                            ("ending_wealth_usd", "cagr", "max_drawdown", "drawdown", "turnover", "cost_usd")}
    _require(digest(json_bytes(result)) == receipt["result_sha256"], "Result checksum mismatch")
    # Older local receipts predate the separate dataset checksum.
    data_hash = digest(json_bytes(dict(body=dataset, sha256=digest(json_bytes(dataset)))))
    if "input_format" in receipt or "dataset_sha256" in receipt:
        _require(receipt.get("dataset_sha256") == data_hash, "Dataset checksum mismatch")
    return dict(state="verified", research_authorized=False, sessions=len(days), resets=resets,
                result_sha256=receipt["result_sha256"], ledger_sha256=hashes, dataset_sha256=data_hash,
                portfolios=portfolios)


def audit(dataset, receipt):
    """Reconcile a separately authenticated v2 bundle and fixed exploratory receipt.

    The caller verifies the manifest pin and transport. This arithmetic check
    establishes neither encrypted recovery nor eligibility for formal research.
    """
    try:
        with localcontext(Context(prec=80)):
            return _verify(dataset, receipt)
    except (KeyError, TypeError, AttributeError, IndexError, DecimalException) as exc:
        raise ValueError("Malformed P16 source or comparison receipt") from exc


def audit_study(dataset, receipt, plan):
    """Independently reconstruct a fixed P18 pair without the simulator or its return index."""
    with localcontext(Context(prec=80)):
        _require(receipt["variant"] == plan and plan["fee_bp"] == "5" and plan["starting_cash_usd"] == "10000"
                 and receipt["state"] == "EXPLORATORY" and receipt["research_authorized"] is False
                 and dataset["research_authorized"] is False and dataset["checkpoint"] == receipt["checkpoint"],
                 "Expected matched exploratory study inputs")
        start, end = date.fromisoformat(plan["start"]), date.fromisoformat(plan["through"])
        calendar = xnys(start, end)
        stamps = calendar.sessions_in_range(start, end)
        days = [s.date().isoformat() for s in stamps]
        closes = [calendar.session_close(s).isoformat() for s in stamps]
        _require(days == receipt["common_sessions"] and len(days) == receipt["expected_sessions"]
                 and (days[0], days[-1]) == (plan["start"], plan["through"]), "Incomplete study calendar")
        arms = ("benchmark", "portfolio")
        symbols = sorted(set().union(*(plan[k]["weights"] for k in arms)))
        _require(dataset["scope"] == ["US:" + s for s in symbols] == sorted(receipt["instruments"]),
                 "Unexpected study scope")
        accounts = {}
        for k in arms:
            weights = {s: D(plan[k]["weights"].get(s, "0")) / 100 for s in symbols}
            _require(plan[k]["frequency"] == "buy_and_hold" and min(weights.values()) >= 0
                     and sum(weights.values()) == 1, "Unexpected study allocation")
            accounts[k] = weights
        source = {}
        for history in dataset["histories"]:
            symbol = history["code"]
            review = receipt["instruments"]["US:" + symbol]
            _require(symbol not in source and history["market"] == "US"
                     and history["listing"] == review["listing"] and not review["blockers"],
                     "Invalid study instrument")
            source[symbol] = _source(history, days, review)
        _require(sorted(source) == symbols, "Missing study history")
        return _accounts(dataset, receipt, days, closes, source, accounts)


def audit_batch(dataset, reports):
    """Reprice each scored P54 ledger from raw closes and corporate actions."""
    with localcontext(Context(prec=90)):
        first = reports[0]
        if first["state"] == "BLOCKED":
            _require(all(r["state"] == "BLOCKED" and "result" not in r for r in reports),
                     "Blocked batch has scores")
            return
        start, end = (date.fromisoformat(first[k]) for k in ("start", "through"))
        cal = xnys(start, end)
        stamps = cal.sessions_in_range(start, end)
        days = [s.date().isoformat() for s in stamps]
        closes = [cal.session_close(s).isoformat() for s in stamps]
        source = {}
        for h in dataset["histories"]:
            address = f"{h['market']}:{h['code']}"
            if address in first["instruments"]:
                source[h["code"]] = _source(h, days, first["instruments"][address])
        _require(len(source) == len(first["instruments"]), "Missing batch histories")
        for report in reports:
            config = report["config"]
            _require(report["checkpoint"] == dataset["checkpoint"] and report["common_sessions"] == days,
                     "Different batch history")
            for label, spec in config["portfolios"].items():
                weights = {s:D(spec["weights"].get(s, "0")) for s in source}
                _ledger(spec["frequency"], report["result"]["ledgers"][label], days, closes, source,
                        weights, cash=D(config["starting_cash_usd"]), rate=D(config["fee_bp"])/10000)
