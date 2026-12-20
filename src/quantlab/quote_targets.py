"""P45.2 scheduled XNYS closes needed to investigate modeled ETF trades."""

from datetime import date
from decimal import Context, Decimal, localcontext

from quantlab import history_accounts
from quantlab.calendar import xnys
from quantlab.fee_trades import TICKET_FLOOR
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def build(ledgers):
    """Share quote lookups across portfolios without netting their separate orders."""
    require(isinstance(ledgers, dict) and ledgers and all(
        isinstance(name, str) and name.strip() for name in ledgers
    ), "Expected named P45 ledgers")
    days = history_accounts.sessions()
    requests = {}
    with localcontext(Context(prec=90)):
        for name in sorted(ledgers):
            rows = ledgers[name]
            require(isinstance(rows, list) and len(rows) == len(days), "Incomplete P45 ledger")
            basket = None
            for day, row in zip(days, rows, strict=True):
                require(isinstance(row, dict) and row.get("date") == day, "Changed P45 session")
                sleeves = row.get("sleeves")
                require(isinstance(sleeves, dict), "Invalid P45 sleeves")
                if basket is None:
                    require("BIL" in sleeves and all(
                        isinstance(s, str) and s and s == s.strip().upper() for s in sleeves
                    ), "Invalid P45 basket")
                    basket = set(sleeves)
                require(sleeves.keys() == basket, "Changed P45 basket")
                gross = Decimal(0)
                for symbol, position in sleeves.items():
                    require(isinstance(position, dict), "Invalid P45 position")
                    trade = _ledger_number(position, "trade_usd")
                    _same(_ledger_number(position, "after_usd"),
                          _ledger_number(position, "marked_usd") + trade, "P45 holding")
                    gross += abs(trade)
                    if day >= "2011-01-01" and abs(trade) >= TICKET_FLOOR:
                        requests.setdefault((symbol, day), {})[name] = str(trade)
                _same(_ledger_number(row, "traded_usd"), gross, "P45 gross trades")

    calendar = xnys(date.fromisoformat(days[0]), date.fromisoformat(days[-1]))
    closes = {day: calendar.session_close(date.fromisoformat(day)).strftime("%Y-%m-%dT%H:%M:%SZ")
              for day in sorted({day for _, day in requests})}
    return [dict(symbol=symbol, session=day, close_utc=closes[day], orders=orders)
            for (symbol, day), orders in sorted(requests.items())]
