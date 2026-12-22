"""Synthetic integration ledger. No archive adapter or historical release authority."""
from datetime import date
from decimal import Context, Decimal, localcontext

from quantlab import explore, stock_actions, stock_master, stock_universe
from quantlab.historian import require


def _fill(marked, prices, cash, target, rate):
    """Fractional shares. Solve net capital plus two-sided fees = pre-trade wealth."""
    gross = cash + sum(marked.values())
    selling = sum((value for sid,value in marked.items() if sid not in target), Decimal(0))
    lo, hi = Decimal(0), gross
    if target:
        values = [marked.get(sid, Decimal(0)) for sid in target]
        if rate == 0 or (not selling and not cash and len(set(values))==1):
            lo = gross
        for _ in range(140 if lo < hi else 0):
            mid = (lo + hi) / 2
            weight = mid / len(target)
            traded = selling + sum(abs(weight-v) for v in values)
            if mid + rate * traded <= gross:
                lo = mid
            else:
                hi = mid
    allocation = {sid: lo / len(target) for sid in target} if lo else {}
    orders = {sid:allocation.get(sid,0)-marked.get(sid,0) for sid in sorted(prices)}
    traded = sum(map(abs,orders.values()),Decimal(0))
    fee = traded * rate
    balance = gross - fee - sum(allocation.values())
    if abs(balance) <= gross * Decimal("1e-70"):
        balance = Decimal(0)
    require(balance >= 0 and (not target or balance <= gross * Decimal("1e-38")),
            "Unbalanced close")
    shares = {sid:value / prices[sid] for sid,value in allocation.items()}
    return shares, balance, orders, fee


def simulate_fixture(days, decisions, master, membership, bars, actions, *,
                     lookback=63, min_dollar_volume=0, fee_bp=5):
    """Decide after close. Reset equally next close. Require explicit action slices.

    No cash interest, margin, taxes or forced liquidation. A known empty selection
    targets cash. A terminal exit cancels a pending order for that security and
    blocks re-entry. Prices are raw USD, keyed by session and ticker.
    """
    require(type(days) is list and len(days)>=2 and days == explore.sessions_for(
        date.fromisoformat(days[0]),date.fromisoformat(days[-1])), "Expected exact calendar")
    require(type(decisions) is list and decisions and decisions[0]==days[0]
            and decisions==sorted(set(decisions)) and set(decisions)<=set(days[:-1]),
            "Expected ordered decisions with next-session fills")
    require(type(actions) is dict and set(actions)==set(days), "Missing action coverage")
    require(type(fee_bp) is int and 0<=fee_bp<=100, "Invalid fee")
    require(type(bars) is list and type(membership) is list, "Expected replayable records")
    with localcontext(Context(prec=80)):
        cash, holdings, retired = Decimal(10000), {}, set()
        pending, ledger, claims = None, [], []
        rate = Decimal(fee_bp)/10000
        by_day = {}
        for bar in bars:
            if bar["known"] == bar["session"]:
                by_day.setdefault(bar["session"],[]).append(bar)
        for day in days:
            event = stock_actions.apply_actions(holdings,cash,actions[day],day,receivables=claims)
            claims = event["receivables"]
            unpaid = sum((item["amount"] for item in claims),Decimal(0))
            require(not retired.intersection(event["exited"]), "Repeated exit")
            retired.update(event["exited"])
            holdings,cash = event["positions"],event["cash"]
            mapping = stock_master.index(master,day,day)
            target = [] if pending is None else [sid for sid in pending if sid not in retired]
            needed = set(holdings).union(target)
            require(not needed.intersection(retired), "Cannot hold retired security")
            prices = {}
            for bar in by_day.get(day,[]):
                sid = mapping.get(bar["ticker"])
                if sid in needed:
                    require(sid not in prices, "Duplicate execution close")
                    stock_universe._positive(bar.get("volume"))
                    prices[sid] = stock_universe._positive(bar.get("close"))
            require(prices.keys()==needed, "Missing execution or valuation close")
            marked = {sid:shares*prices[sid] for sid,shares in holdings.items()}
            orders,fee,turnover = {},Decimal(0),Decimal(0)
            if pending is not None:
                holdings,cash,orders,fee = _fill(marked,prices,cash,target,rate)
                # Pending proceeds contribute to NAV but cannot fund purchases.
                nav = unpaid + event["cash"] + sum(marked.values())
                turnover = sum(map(abs,orders.values()),Decimal(0))/nav if nav else Decimal(0)
            wealth = unpaid + cash + sum(shares*prices[sid] for sid,shares in holdings.items())
            signal = None
            if day in decisions:
                signal = stock_universe.select(master,membership,bars,day,lookback=lookback,
                                               min_dollar_volume=min_dollar_volume)
                require(not retired.intersection(signal["eligible"]), "Retired member")
            ledger.append(dict(session=day, positions=holdings.copy(), cash=cash, wealth=wealth,
                               receivables=claims, unpaid=unpaid, payments=event["payments"],
                               actions=event["ledger"], orders=orders, fee=fee, turnover=turnover,
                               signal=signal))
            pending = signal["eligible"] if signal is not None else None
        return dict(state="SYNTHETIC_ONLY",research_authorized=False, ledger=ledger)
