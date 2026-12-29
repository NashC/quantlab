"""P44.1 order size relative to the previous 20 sessions of ETF dollar volume."""
from quantlab import volume_basis

from collections import deque
from decimal import Context, Decimal as D, localcontext
from statistics import median

from quantlab import bond_omit, history_accounts
from quantlab.fee_trades import TICKET_FLOOR
from quantlab.historian import require
from quantlab.research_engine import _amount, _date, _ledger_number

SYMBOLS = tuple(sorted((*bond_omit.FUNDS, "BIL")))
WINDOW = 20


def build(data, panel):
    """Use the frozen raw close and share volume. Never shorten or forward-fill a window."""
    days = history_accounts.sessions()
    require(isinstance(panel, dict) and set(panel) == set(SYMBOLS), "Changed bond universe")
    require(isinstance(data, dict) and isinstance(data.get("histories"), list), "Missing ETF histories")
    result = {day:{} for day in days}
    seen = set()
    with localcontext(Context(prec=90)):
        for history in data["histories"]:
            require(isinstance(history, dict) and history.get("code") in SYMBOLS
                    and history["code"] not in seen and history.get("market", "US") == "US"
                    and isinstance(history.get("prices"), list), "Unexpected ETF history")
            name = history["code"]
            basis = volume_basis.history_basis(history)
            seen.add(name)
            prices = {}
            for bar in history["prices"]:
                require(isinstance(bar, dict), "Invalid ETF bar")
                day = bar.get("session")
                _date(day)
                if day in result:
                    require(day not in prices, "Duplicate ETF session")
                    prices[day] = bar
            require(isinstance(panel[name], list) and len(panel[name]) == len(days), "Invalid panel length")
            trailing = deque(maxlen=WINDOW)
            for day, row in zip(days, panel[name], strict=True):
                require(isinstance(row, dict) and row.get("date") == day and day in prices,
                        "Missing or changed ETF session")
                price = _amount(prices[day].get("close_price"))
                require(price > 0 and price == _amount(row.get("close")), "Changed ETF close")
                result[day][name] = (median(trailing) if len(trailing) == WINDOW and None not in trailing
                                     else None)
                raw = prices[day].get("volume")
                volume = D(0) if raw is None else _amount(raw, computed=True)
                trailing.append(price * basis.shares(day, volume) if volume > 0 else None)
    require(seen == set(SYMBOLS), "Incomplete bond history")
    return result


def evaluate(rows, medians):
    """Report maximum modeled trade as bp of typical dollar volume, never as an execution fee."""
    days = history_accounts.sessions()
    require(isinstance(rows, list) and len(rows) == len(days)
            and isinstance(medians, dict) and set(medians) == set(days), "Changed liquidity calendar")
    result = {name:dict(tickets=0, missing=0, max_bp=None, max_day=None) for name in SYMBOLS}
    with localcontext(Context(prec=90)):
        for day, row in zip(days, rows, strict=True):
            require(isinstance(row, dict) and row.get("date") == day
                    and isinstance(row.get("sleeves"), dict) and row["sleeves"].keys() == result.keys()
                    and isinstance(medians[day], dict) and medians[day].keys() == result.keys(),
                    "Unexpected liquidity ledger")
            for name, position in row["sleeves"].items():
                require(isinstance(position, dict), "Invalid ETF position")
                size = abs(_ledger_number(position, "trade_usd"))
                value = medians[day][name]
                require(value is None or (isinstance(value,D) and value.is_finite() and value > 0),
                        "Invalid trailing dollar volume")
                if day < "2011" or size < TICKET_FLOOR:
                    continue
                stats = result[name]
                stats["tickets"] += 1
                if value is None:
                    stats["missing"] += 1
                    continue
                bp = 10000 * size / value
                if stats["max_bp"] is None or bp > D(stats["max_bp"]):
                    stats.update(max_bp=str(bp), max_day=day)
    return result
