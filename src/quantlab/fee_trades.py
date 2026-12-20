"""P43.3 gross ETF trading volume and charges in the scoring period."""

from decimal import Context, Decimal as D, localcontext

from quantlab import bond_omit, history_accounts
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same

TICKET_FLOOR = D("1e-30")


def evaluate(rows, fee):
    """Count one net order per fund and close, including both purchases and sales.

    Only the ticket count and largest ticket ignore amounts below 1e-30 USD.
    Gross notional and fee reconciliation retain every modeled fractional trade.
    """
    require(type(fee) is int and fee in (0, 1, 5, 15, 30), "Unexpected P43 trading cost")
    days = history_accounts.sessions()
    require(isinstance(rows, list) and len(rows) == len(days), "Incomplete P43 ledger")
    amounts = dict.fromkeys(sorted((*bond_omit.FUNDS, "BIL")), D(0))
    largest = D(0)
    tickets = 0
    with localcontext(Context(prec=90)):
        for day, row in zip(days, rows, strict=True):
            require(isinstance(row, dict) and row.get("date") == day, "Changed P43 session")
            sleeves = row.get("sleeves")
            require(isinstance(sleeves, dict) and sleeves.keys() == amounts.keys(), "Changed P43 basket")
            gross = D(0)
            for name, position in sleeves.items():
                require(isinstance(position, dict), "Invalid P43 position")
                trade = _ledger_number(position, "trade_usd")
                _same(_ledger_number(position, "after_usd"),
                      _ledger_number(position, "marked_usd") + trade, "P43 holding")
                size = abs(trade)
                gross += size
                if day >= "2011":
                    amounts[name] += size
                    if size >= TICKET_FLOOR:
                        tickets += 1
                        largest = max(largest, size)
            _same(_ledger_number(row, "traded_usd"), gross, "P43 gross trades")
            charge = _ledger_number(row, "cost_usd")
            _same(charge, gross * fee / 10000, "P43 trading charge")
            _same(charge, _ledger_number(row, "fees_usd") + _ledger_number(row, "slippage_usd"),
                  "P43 charge components")
        return dict(traded=str(sum(amounts.values())), by_symbol={k:str(v) for k,v in amounts.items()},
                    max_ticket=str(largest), tickets=tickets)
