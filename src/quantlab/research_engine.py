"""Deterministic, fixed-weight study arithmetic on a separately qualified return panel."""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Context, Decimal, InvalidOperation, localcontext
from fractions import Fraction

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import SourceRow
from quantlab.diagnostics import drawdown_detail
from quantlab.portfolio import Rebalance, _account_marks, ordered_weights
from quantlab.robustness import _rolling, _windows

_FIELDS = {"schema", "starting_cash_usd", "fee_bp", "slippage_bp", "benchmark", "portfolios",
           "rolling_sessions", "stress"}
_FIXED = r"(?:[0-9]*\.)?[0-9]+"
_COMPUTED = rf"-?{_FIXED}(?:[Ee][+-]?[0-9]{{1,3}})?"


def _amount(value, *, computed=False):
    if (not isinstance(value, str) or len(value) > (90 if computed else 40)
            or not re.fullmatch(_COMPUTED if computed else _FIXED, value)):
        raise ValueError("Expected a bounded decimal string")
    return Decimal(value)


def _date(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected an ISO session date")
    return date.fromisoformat(value)


def _name(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", value)


def validate_config(config, symbols):
    """Validate the entire study plan, including the benchmark and symbol union."""
    if (not isinstance(config, dict) or config.keys() != _FIELDS or type(config["schema"]) is not int
            or config["schema"] != 1 or type(config["rolling_sessions"]) is not int
            or config["rolling_sessions"] <= 0 or not isinstance(config["stress"], list)):
        raise ValueError("Use the complete version 1 study configuration and a positive rolling horizon")
    with localcontext(Context(prec=50)):
        if (_amount(config["starting_cash_usd"]) <= 0
                or _amount(config["fee_bp"]) + _amount(config["slippage_bp"]) >= 10000):
            raise ValueError("Expected positive starting cash and combined costs below 10,000 bp")
    portfolios = config["portfolios"]
    if (not isinstance(portfolios, dict) or not _name(config["benchmark"])
            or config["benchmark"] not in portfolios):
        raise ValueError("The benchmark must identify one of the portfolios")
    used = set()
    expected = set(symbols)
    for name, spec in portfolios.items():
        if (not _name(name) or not isinstance(spec, dict) or spec.keys() != {"weights", "frequency"}
                or not isinstance(spec["weights"], dict) or not spec["weights"].keys() <= expected):
            raise ValueError("Invalid portfolio name, fields or weight symbols")
        Rebalance(spec["frequency"])
        weights = {symbol: _amount(value) for symbol, value in spec["weights"].items()}
        ordered_weights(weights)
        used.update(s for s, weight in weights.items() if weight)
    if used != expected:
        raise ValueError("Positive portfolio weights must collectively cover the exact panel")
    seen = set()
    for event in config["stress"]:
        if (not isinstance(event, dict) or event.keys() != {"name", "start", "through"}
                or not _name(event["name"]) or event["name"] in seen
                or _date(event["start"]) >= _date(event["through"])):
            raise ValueError("Each stress window needs a unique name and two ordered session dates")
        seen.add(event["name"])


def validate_rows(rows):
    """Check the calendar and independently reconcile the economic chain from its ex-date terms."""
    if not isinstance(rows, list) or len(rows) < 2 or any(not isinstance(r, dict) for r in rows):
        raise ValueError("Expected at least two consecutive closing records")
    days = [_date(row.get("date")) for row in rows]
    if days[-1] <= days[0]:
        raise ValueError("Expected increasing session dates")
    calendar = xnys(days[0], days[-1])
    if days != [stamp.date() for stamp in calendar.sessions_in_range(days[0], days[-1])]:
        raise ValueError("Expected exactly one row per consecutive XNYS session")
    with localcontext(Context(prec=65)):
        for i, row in enumerate(rows):
            required = ("total_index", "cash", "split", "total_return") if i else ("total_index",)
            for field in required:
                if row.get(field) is None:
                    raise ValueError(f"Missing {field} on {days[i]}")
            close = _amount(row.get("close"))
            index = _amount(row.get("total_index"), computed=True)
            if close <= 0 or index <= 0:
                raise ValueError("Expected positive closes and total return index")
            if not i:
                if index != 1 or any(row.get(key, "") is not None for key in ("cash", "split", "total_return")):
                    raise ValueError("Opening record must be a unit baseline without earned returns or actions")
            else:
                cash = _amount(row.get("cash"))
                split = _amount(row.get("split"))
                growth = 1 + _amount(row.get("total_return"), computed=True)
                expected = split * (close + cash) / prior_close
                # Tolerate only serialization noise in the independently reconstructed chain.
                tolerance = Decimal("1e-24") * expected
                if (split <= 0 or growth <= 0 or abs(growth - expected) > tolerance
                        or abs(index / prior_index - expected) > tolerance):
                    raise ValueError(f"Inconsistent reconstructed return on {days[i]}")
            prior_close, prior_index = close, index


@dataclass(frozen=True, slots=True)
class _Close:
    symbol: str
    session: date
    close_utc: datetime
    raw_close: Decimal
    adjusted_close: Decimal  # The shared accounting kernel consumes our reinvested index here.
    raw_source: SourceRow

    @property
    def adjusted_source(self):
        return self.raw_source


def _inputs(panel, symbols):
    for symbol in symbols:
        validate_rows(panel[symbol])
    days = [_date(row["date"]) for row in panel[symbols[0]]]
    calendar = xnys(days[0], days[-1])
    hashes = {s: digest(json_bytes(panel[s])) for s in symbols}
    if any(len(panel[s]) != len(days) or panel[s][0]["date"] != days[0].isoformat() for s in symbols):
        raise ValueError("All funds must cover identical sessions")
    inputs = []
    for i, day in enumerate(days):
        when = calendar.session_close(day).to_pydatetime()
        inputs.append(tuple(_Close(s, day, when, Decimal(panel[s][i]["close"]),
                                   Decimal(panel[s][i]["total_index"]), SourceRow(hashes[s], i + 1))
                            for s in symbols))
    return days, inputs


def _volatility(changes):
    if len(changes) < 2:
        return None
    if min(changes) == max(changes):
        return Decimal(0)
    mean = sum(changes) / len(changes)
    return (252 * sum((value - mean) ** 2 for value in changes) / (len(changes) - 1)).sqrt()


def _entry(mark, fee, slippage):
    # Emit JSON primitives directly so a long study need not serialize and reparse every ledger.
    return dict(
        date=mark.session.isoformat(), close_utc=mark.close_utc.isoformat(), action=mark.action,
        gross_return=str(mark.gross_interval_return), net_return=str(mark.net_interval_return),
        wealth_before_costs_usd=str(mark.wealth_before_fees_usd), wealth_usd=str(mark.wealth_after_fees_usd),
        traded_usd=str(mark.traded_usd), turnover=str(mark.turnover), cost_usd=str(mark.fees_usd),
        fees_usd=str(fee * mark.traded_usd), slippage_usd=str(slippage * mark.traded_usd),
        drawdown=str(mark.drawdown),
        sleeves={s.symbol: dict(close=str(s.raw_close), total_index=str(s.adjusted_close),
                                marked_usd=str(s.marked_usd), trade_usd=str(s.trade_usd),
                                after_usd=str(s.after_usd), weight=str(s.weight_after_close))
                 for s in mark.sleeves},
    )


def _ledger_number(record, field):
    """Validate the emitted representation before applying any arithmetic tolerance."""
    text = record.get(field)
    if isinstance(text, str):
        try:
            value = Decimal(text)
        except InvalidOperation:
            pass
        else:
            if (value.is_finite() and str(value) == text
                    and (value >= 0 or field in ("trade_usd", "net_return", "gross_return"))
                    and (field not in ("weight", "drawdown") or value <= 1)):
                return value
    raise ValueError(f"Invalid portfolio ledger value for {field}")


def _audit_ledger(panel, config, spec, ledger, *, fill_weights=None):
    """Reconcile emitted balances from raw closes and actions without using the total index."""
    with localcontext(Context(prec=90)):
        wealth = peak = cash = Decimal(config["starting_cash_usd"])
        rates = [Decimal(config[k]) / 10000 for k in ("fee_bp", "slippage_bp")]
        balances = dict.fromkeys(panel, Decimal(0))
        targets = {s: Decimal(spec["weights"].get(s, "0")) for s in panel}
        period = {"monthly": 1, "quarterly": 3, "annual": 12, "buy_and_hold": None}[spec["frequency"]]
        previous = None
        timeline = next(iter(panel.values()))
        calendar = xnys(_date(timeline[0]["date"]), _date(timeline[-1]["date"]))
        for i, (row, bar) in enumerate(zip(ledger, timeline, strict=True)):
            day = _date(bar["date"])
            bucket = (day.year, (day.month - 1) // period) if period else None
            action = "entry" if not i else "rebalance" if bucket != previous else "hold"
            previous = bucket
            if fill_weights is not None:
                if i:
                    action = "rebalance" if bar["date"] in fill_weights else "hold"
                if action != "hold":
                    targets = fill_weights[bar["date"]]
            if row["date"] != bar["date"] or row["action"] != action or row["sleeves"].keys() != panel.keys():
                raise ValueError(f"Portfolio calendar or holdings mismatch on {day}")
            if row.get("close_utc") != calendar.session_close(day).isoformat():
                raise ValueError(f"Portfolio ledger source timestamp mismatch on {day}")

            def check(value, expected):
                if abs(Decimal(value) - expected) > Decimal("1e-42") * max(wealth, abs(expected)):
                    raise ValueError(f"Independent portfolio reconciliation failed on {day}")

            traded = Decimal(0)
            gross = cash if not i else Decimal(0)
            for symbol, series in panel.items():
                sleeve = row["sleeves"][symbol]
                entry = series[i]
                if (sleeve.get("close") != str(Decimal(entry["close"]))
                        or sleeve.get("total_index") != str(Decimal(entry["total_index"]))):
                    raise ValueError(f"Portfolio ledger source mismatch for {symbol} on {day}")
                marked = Decimal(0)
                if i:
                    shares = balances[symbol] / Decimal(series[i - 1]["close"])
                    marked = shares * Decimal(entry["split"]) * (Decimal(entry["close"]) + Decimal(entry["cash"]))
                before = _ledger_number(sleeve, "marked_usd")
                trade = _ledger_number(sleeve, "trade_usd")
                after = _ledger_number(sleeve, "after_usd")
                # A dynamic mandate can liquidate a previously owned sleeve at this close.
                liquidating = fill_weights is not None and action == "rebalance"
                if not targets[symbol] and (after or _ledger_number(sleeve, "weight")
                                            or (not liquidating and (before or trade))):
                    raise ValueError(f"Unexpected exposure to zero-weight {symbol} on {day}")
                check(before, marked)
                if action == "hold" and trade:
                    raise ValueError(f"Trade outside the rebalance schedule on {day}")
                balances[symbol] = marked + trade
                check(after, balances[symbol])
                gross += marked
                traded += abs(trade)
            net = gross - traded * sum(rates)
            check(_ledger_number(row, "wealth_before_costs_usd"), gross)
            check(_ledger_number(row, "traded_usd"), traded)
            check(_ledger_number(row, "fees_usd"), traded * rates[0])
            check(_ledger_number(row, "slippage_usd"), traded * rates[1])
            check(_ledger_number(row, "cost_usd"), traded * sum(rates))
            check(_ledger_number(row, "wealth_usd"), net)
            check(sum(balances.values()), net)
            check((1 + _ledger_number(row, "net_return")) * wealth, net)
            check((1 + _ledger_number(row, "gross_return")) * wealth, gross)
            check(_ledger_number(row, "turnover") * gross, traded)
            peak = max(peak, net)
            check((1 - _ledger_number(row, "drawdown")) * peak, net)
            for symbol, amount in balances.items():
                check(_ledger_number(row["sleeves"][symbol], "weight") * net, amount)
                if action != "hold":
                    check(targets[symbol] * net, amount)
            wealth = net


def simulate(panel, config, *, _benchmark_cache=None):
    """Price a complete, prequalified study. This pure calculation grants no approval."""
    if not isinstance(panel, dict) or not panel:
        raise ValueError("Expected a panel of fund histories")
    validate_config(config, panel)
    symbols = sorted(panel)
    days, inputs = _inputs(panel, symbols)
    intervals = config["rolling_sessions"]
    positions = {day.isoformat(): i for i, day in enumerate(days)}
    windows = {}
    for event in config["stress"]:
        if event["start"] not in positions or event["through"] not in positions:
            raise ValueError(f"Stress window {event['name']} must use two sessions inside the study")
        windows[event["name"]] = slice(positions[event["start"]], positions[event["through"]] + 1)
    cash = Decimal(config["starting_cash_usd"])
    benchmark = config["benchmark"]
    summaries, ledgers = {}, {}
    with localcontext(Context(prec=50)):
        fee = Decimal(config["fee_bp"]) / 10000
        slippage = Decimal(config["slippage_bp"]) / 10000
        for name in [benchmark, *sorted(config["portfolios"].keys() - {benchmark})]:
            spec = config["portfolios"][name]
            weights = tuple(Decimal(spec["weights"].get(s, "0")) for s in symbols)
            # Scope reuse to one batch. Still audit each ledger and replay without the cache.
            reuse = name == benchmark and _benchmark_cache is not None
            if reuse:
                key = digest(json_bytes([panel, spec, config["starting_cash_usd"],
                                         config["fee_bp"], config["slippage_bp"]]))
            if reuse and key in _benchmark_cache:
                marks, cagr = _benchmark_cache[key]
            else:
                marks, cagr = _account_marks(inputs, symbols, weights, Rebalance(spec["frequency"]),
                                              cash, (fee + slippage) * 10000)
                if reuse:
                    _benchmark_cache[key] = marks, cagr
            ledger = [_entry(m, fee, slippage) for m in marks]
            _audit_ledger(panel, config, spec, ledger)
            ledgers[name] = ledger
            path = [m.wealth_after_fees_usd for m in marks]
            returns = [m.net_interval_return for m in marks[1:]]
            cumulative = path[-1] / cash - 1
            fractions = list(map(Fraction, path))
            if name == benchmark:
                reference = _windows(fractions, intervals)
                reference_total = cumulative
                reference_path = path
                reference_daily = returns
            stress = {}
            for event, scope in windows.items():
                values = path[scope]
                comp = reference_path[scope]
                stress[event] = dict(total_return=values[-1] / values[0] - 1,
                                     benchmark_return=comp[-1] / comp[0] - 1,
                                     drawdown=drawdown_detail(days[scope], values))
            summaries[name] = dict(
                sessions=len(days), ending_wealth_usd=path[-1], total_return=cumulative, cagr=cagr,
                annualized_volatility=_volatility(returns), excess_return=cumulative - reference_total,
                annualized_tracking_error=_volatility([x - y for x, y in zip(returns, reference_daily, strict=True)]),
                max_drawdown=max(m.drawdown for m in marks),
                drawdown=drawdown_detail(["initial_cash", *days], [cash, *path]),
                turnover=sum(m.turnover for m in marks), cost_usd=sum(m.fees_usd for m in marks),
                fees_usd=sum(m.traded_usd * fee for m in marks),
                slippage_usd=sum(m.traded_usd * slippage for m in marks),
                closing_weights={s.symbol: s.weight_after_close for s in marks[-1].sleeves},
                rolling=_rolling(days, fractions, reference, intervals), stress=stress,
                ledger_sha256=digest(json_bytes(ledger)),
            )
    return dict(summary=json.loads(json_bytes(summaries)), ledgers=ledgers)
