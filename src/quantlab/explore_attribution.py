"""Matched peak-to-trough attribution for verified exploratory comparisons."""

import json
from datetime import date
from decimal import Context, Decimal, localcontext

from quantlab import explore_variants
from quantlab.codec import digest, json_bytes
from quantlab.diagnostics import drawdown_detail
from quantlab.historian import require
from quantlab.research_engine import _ledger_number

_NAMES = ("benchmark", "portfolio")
_TOLERANCE = Decimal("1e-42")


def _check(actual, expected, scale):
    require(abs(actual - expected) <= _TOLERANCE * scale, "Drawdown attribution failed to reconcile")


def _path(ledger, summary, sessions, symbols, cash, fee):
    require(digest(json_bytes(ledger)) == summary["ledger_sha256"], "Ledger checksum mismatch")
    wealth = [cash]
    for day, row in zip(sessions, ledger, strict=True):
        require(row["date"] == day and row["sleeves"].keys() == symbols, "Mismatched sessions or sleeves")
        opening = len(wealth) == 1
        gross = cash if opening else Decimal(0)
        traded = closing = Decimal(0)
        for sleeve in row["sleeves"].values():
            marked = _ledger_number(sleeve, "marked_usd")
            trade = _ledger_number(sleeve, "trade_usd")
            after = _ledger_number(sleeve, "after_usd")
            require(not opening or not marked, "Unexpected exposure before entry")
            _check(marked + trade, after, max(marked, after))
            gross += marked
            traded += abs(trade)
            closing += after
        cost = _ledger_number(row, "cost_usd")
        net = _ledger_number(row, "wealth_usd")
        require(net > 0, "Expected positive portfolio wealth")
        _check(traded * fee, cost, gross)
        _check(gross - cost, net, gross)
        _check(closing, net, gross)
        wealth.append(net)

    # Match the engine's precision, peak tie rule and censoring at the final close.
    with localcontext(Context(prec=50)):
        detail = drawdown_detail(["initial_cash", *map(date.fromisoformat, sessions)], wealth)
        require(json_bytes(detail) == json_bytes(summary["drawdown"])
                and (detail["loss"] if detail else 0) == _ledger_number(summary, "max_drawdown"),
                "Drawdown summary differs from the ledger")
    return wealth


def _contributions(ledger, wealth, symbols, start, end):
    # Wealth index 0 is uninvested cash. Ledger row i bridges wealth[i] to wealth[i+1].
    gains = dict.fromkeys(sorted(symbols), Decimal(0))
    costs = Decimal(0)
    for i in range(start, end):
        row = ledger[i]
        for symbol, sleeve in row["sleeves"].items():
            prior = Decimal(ledger[i - 1]["sleeves"][symbol]["after_usd"]) if i else 0
            gains[symbol] += Decimal(sleeve["marked_usd"]) - prior
        costs -= Decimal(row["cost_usd"])

    # Transfers between sleeves create no P&L. Normalize each path by its own
    # wealth at the common starting instant, including entry fees only from cash.
    base = wealth[start]
    with localcontext(Context(prec=50)):
        sleeves = {symbol: value / base for symbol, value in gains.items()}
        costs /= base
    return _breakdown(sleeves, costs, wealth[end] / base - 1)


def _breakdown(sleeves, costs, expected):
    net = sum(sleeves.values()) + costs
    _check(net, expected, max(1, abs(expected)))
    return dict(net_return=net, sleeves=sleeves, costs=costs)


def _episode(detail, ledgers, paths, symbols, positions):
    if detail is None:
        return None
    start, end = positions[detail["peak"]], positions[detail["trough"]]
    matched = {name: _contributions(ledgers[name], paths[name], symbols, start, end) for name in _NAMES}
    p, b = matched["portfolio"], matched["benchmark"]
    difference = _breakdown({s: value - b["sleeves"][s] for s, value in p["sleeves"].items()},
                            p["costs"] - b["costs"], p["net_return"] - b["net_return"])
    return dict(**detail, **matched, difference=difference)


def explain(report):
    """Explain a scored explore_variants.run or reopen result. Reopen saved receipts first.

    Each key (benchmark, portfolio) maps to null for no drawdown, or to its own
    peak (ISO date or initial_cash), trough, positive loss, recovery (null if
    open), and days_from_trough to recovery or the last close. Each episode adds
    benchmark, portfolio and difference (portfolio minus benchmark) over the
    same interval. Each contains net_return, sleeves keyed by symbol and costs
    (charges negative). All returns, losses and contributions are decimal strings
    in fractional units. Sleeve contributions plus costs give net_return.
    """
    require(isinstance(report, dict) and report.get("state") == "EXPLORATORY"
            and report.get("research_authorized") is False and "variant" in report,
            "Expected a scored exploratory comparison")
    with localcontext(Context(prec=90)):
        config, addresses, sessions = explore_variants._configuration(report["variant"])
        require(config == report["config"] and sessions == report["common_sessions"]
                and report["start"] == sessions[0] and report["through"] == sessions[-1],
                "Comparison settings mismatch")
        result = report["result"]
        require(digest(json_bytes(result)) == report["result_sha256"], "Result checksum mismatch")
        ledgers, summary = result["ledgers"], result["summary"]
        require(ledgers.keys() == summary.keys() == set(_NAMES), "Expected a paired comparison")
        cash, fee = Decimal(config["starting_cash_usd"]), Decimal(config["fee_bp"]) / 10000
        symbols = {address.removeprefix("US:") for address in addresses}
        paths = {name: _path(ledgers[name], summary[name], sessions, symbols, cash, fee) for name in _NAMES}
        positions = {day: i for i, day in enumerate(["initial_cash", *sessions])}
        episodes = {name: _episode(summary[name]["drawdown"], ledgers, paths, symbols, positions)
                    for name in _NAMES}
        return json.loads(json_bytes(episodes))
