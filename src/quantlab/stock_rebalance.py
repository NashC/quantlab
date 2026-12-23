"""Long-only constant weights with fractional trades and separately settled USD dividends."""
from datetime import date
from decimal import Decimal, localcontext

from quantlab.explore import sessions_for
from quantlab.historian import require

ZERO = Decimal(0)


def _trade(marked, cash, weights, rate):
    gross = cash + sum(marked.values())
    total = sum(weights.values())
    def orders(capital):
        return {s:capital*w/total-marked[s] for s,w in weights.items()}
    # Avoid bisection dust and artificial turnover on an unchanged portfolio.
    if all(abs(x) <= gross*Decimal("1e-50") for x in orders(gross).values()):
        return {s:v for s,v in marked.items() if v},cash,dict.fromkeys(weights,ZERO),ZERO
    lo, hi = ZERO, gross
    if rate:
        for _ in range(180):
            mid = (lo+hi)/2
            cost = rate*sum(abs(v) for v in orders(mid).values())
            if mid+cost <= gross:
                lo = mid
            else:
                hi = mid
    else:
        lo = gross
    trades = orders(lo)
    fee = rate*sum(abs(v) for v in trades.values())
    balance = gross-lo-fee
    require(0 <= balance <= gross*Decimal("1e-50"), "Unbalanced trades")
    return {s:lo*w/total for s,w in weights.items() if w},balance,trades,fee


def simulate(days, prices, weights, interval, cost, *, events):
    """Input paths must already be qualified for identity, actions and prices.

    First day is the decision. Reset at next close and every interval thereafter.
    Final liquidation supersedes any scheduled reset. Open claims remain in NAV.
    """
    require(type(interval) is int and interval>0 and type(cost) is int and 0<=cost<=100,
            "Invalid schedule or cost")
    require(len(days)>=3 and days==sessions_for(date.fromisoformat(days[0]), date.fromisoformat(days[-1])),
            "Missing session")
    require(weights and set(prices)==set(weights) and all(type(w) is int and w>=0 for w in weights.values())
            and sum(weights.values())>0, "Invalid portfolio")
    # JSON receipts sort keys. Sum and trade in this same order before saving.
    weights = dict(sorted(weights.items()))
    paths = {s:[Decimal(str(x)) for x in prices[s]] for s in weights}
    require(all(len(p)==len(days) and all(v.is_finite() and v>0 for v in p) for p in paths.values()),
            "Invalid close history")
    require(isinstance(events,list) and all(e["symbol"] in weights and e["ex_date"] in days for e in events),
            "Unexpected dividend")
    from quantlab.stock_cash_events import TERMS, _event
    expected = {(s,d) for s,d in TERMS if s in weights and d in days}
    require(len(expected)==len(events) and {(e["symbol"],e["ex_date"]) for e in events}==expected
            and all(e==_event(e["symbol"],e["ex_date"],e["source"]) for e in events),
            "Incomplete dividend ledger")
    with localcontext() as ctx:
        ctx.prec = 80
        rate = Decimal(cost)/10000
        shares, cash, claims = {}, Decimal(10000), []
        marks, fills, ledger = [cash], [], []
        peak, drawdown = cash, ZERO
        for i,day in enumerate(days[1:],1):
            if events:
                from quantlab.stock_cash_events import apply
                update = apply(shares,cash,events,day,receivables=claims)
                cash, claims = update["cash"],update["receivables"]
                if update["ledger"] or update["payments"]:
                    ledger.append(dict(day=day,entries=update["ledger"],payments=update["payments"]))
            marked = {s:shares.get(s,ZERO)*path[i] for s,path in paths.items()}
            final = i==len(days)-1
            if final or (i-1)%interval==0:
                if final:
                    trades = {s:-v for s,v in marked.items()}
                    fee = sum(marked.values())*rate
                    cash += sum(marked.values())-fee
                    marked = {}
                else:
                    marked,cash,trades,fee = _trade(marked,cash,weights,rate)
                shares = {s:v/paths[s][i] for s,v in marked.items()}
                fills.append(dict(decision=days[i-1],execution=day,trades=trades,fee=fee))
            nav = cash+sum(marked.values())+sum(c["amount"] for c in claims)
            marks.append(nav)
            peak = max(peak,nav)
            drawdown = min(drawdown,nav/peak-1)
        return dict(marks=marks,ending_cash=cash,ending_nav=marks[-1],receivables=claims,
                    net_return=marks[-1]/marks[0]-1,drawdown=drawdown,fills=fills,ledger=ledger,
                    buy_fee=fills[0]["fee"],sell_fee=fills[-1]["fee"],
                    reset_fees=sum((f["fee"] for f in fills[1:-1]),ZERO),
                    traded=sum(abs(x) for f in fills for x in f["trades"].values()))
