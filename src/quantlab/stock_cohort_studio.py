"""Local scheduled-addition comparisons on the reviewed receipt prefix."""
from datetime import date, timedelta
from decimal import Decimal, localcontext
from fractions import Fraction
from quantlab.stock_cohort_runner import SESSIONS
from quantlab.explore import sessions_for

from quantlab import additions_pilot, explore_studies, explore_variants, pilot_projection, world_trade_dates
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.lineage import _provenance


def inventory():
    from quantlab.stock_cohort_runner import run
    return run()


def _allocate(prices, symbols, days, fee, weights):
    # Fixed initial weights are equivalent to separately funded buy-and-hold sleeves.
    sleeves = {s:additions_pilot.account(prices, [s], days, fee=fee) for s in symbols if weights[s]}
    with localcontext() as ctx:
        ctx.prec = 80
        def blend(values):
            return sum(weights[s]*values[s] for s in sleeves)/sum(weights.values())
        marks = [blend({s:a["marks"][i] for s,a in sleeves.items()}) for i in range(len(days))]
        fees = {key:blend({s:a[key] for s,a in sleeves.items()}) for key in ("buy_fee","sell_fee")}
        return dict(marks=marks, ending_cash=marks[-1], net_return=marks[-1]/marks[0]-1,
                    drawdown=min(v/max(marks[:i+1])-1 for i,v in enumerate(marks)), **fees)


def calculate(row, holding, cost, strategy=None):
    require(row["state"] == "COMPLETE" and len(row["days"]) == 22, "Cohort has unresolved evidence")
    require(type(holding) is int and 1 <= holding <= 20 and type(cost) is int and 0 <= cost <= 100,
            "Use 1–20 trading intervals and 0–100 whole basis points")
    symbols = row["symbols"]
    require(symbols and len(set(symbols)) == len(symbols), "Invalid candidate list")
    interval = None
    if isinstance(strategy,dict) and "interval" in strategy:
        strategy = strategy.copy()
        interval = strategy.pop("interval")
        require(type(interval) is int and interval in (5,10) and interval < holding
                and set(strategy) <= {"weights"} and len(symbols)>1,
                "Rebalancing requires multiple stocks and a longer holding period")
        strategy = strategy or None
    offset = 0
    if strategy is not None:
        require(isinstance(strategy,dict) and set(strategy) in ({"weights"},{"leader"}), "Unknown strategy")
        if "leader" in strategy:
            require(type(strategy["leader"]) is int and strategy["leader"] == 5 and len(symbols)>1
                    and holding <= 15, "Five-session ranking needs multiple stocks and up to 15 intervals")
            offset = 5
        else:
            weights = strategy["weights"]
            require(isinstance(weights,dict) and set(weights)==set(symbols)
                    and all(type(w) is int and 0<=w<=100 for w in weights.values())
                    and sum(weights.values())==100, "Use whole percentages totaling 100")
    days = row["days"][offset:offset+holding+2]
    first = date.fromisoformat(row["effective"])
    require(row["days"] == sessions_for(first, first+timedelta(days=45))[:22], "Invalid exchange calendar")
    require(len(days) == holding+2 and row["days"][0] == row["effective"] and days == sorted(set(days))
            and all(len(v) == 22 for v in row["prices"].values())
            and "SPY" not in symbols and set(row["prices"]) == {*symbols, "SPY"}, "Incomplete cohort")
    full = {k:[Decimal(str(x)) for x in v] for k,v in row["prices"].items()}
    require(all(v.is_finite() and v>0 for path in full.values() for v in path), "Invalid candidate history")
    from quantlab.stock_cash_events import TERMS, _event
    expected = {(s,d) for s,d in TERMS if s in symbols and d in row["days"]}
    events = row.get("dividends",[])
    require(len(events)==len(expected) and {(e["symbol"],e["ex_date"]) for e in events}==expected
            and all(e==_event(e["symbol"],e["ex_date"],row["receipts"]["div US "+e["symbol"]])
                    for e in events),"Incomplete cash evidence")
    events = [e for e in events if e["ex_date"] in days]
    if offset:
        require(not any(e["ex_date"] in row["days"][:offset+1] for e in row.get("dividends",[])),
                "Dividend in ranking window")
        score = {s:Fraction(full[s][offset])/Fraction(full[s][0]) for s in symbols}
        best = max(score.values())
        weights = {s:int(score[s]==best) for s in symbols}
    prices = {k:v[offset:offset+len(days)] for k,v in full.items()}
    fee = Decimal(cost) / 10000
    from quantlab.stock_rebalance import simulate
    stocks = {s:prices[s] for s in symbols}
    basket = (simulate(days,stocks,dict.fromkeys(symbols,1),len(days),cost,events=events)
              if events else additions_pilot.account(prices, symbols, days, fee=fee))
    benchmark = additions_pilot.account(prices, ["SPY"], days, fee=fee)
    extra = {}
    if strategy is not None:
        extra = dict(equal_weight=basket, allocation=weights)
        basket = (simulate(days,stocks,weights,len(days),cost,events=events)
                  if events else _allocate(prices,symbols,days,fee,weights))
    if interval is not None:
        target = extra.get("allocation",dict.fromkeys(symbols,1))
        extra.update(buy_hold=basket, interval=interval)
        basket = simulate(days,stocks,target,interval,cost,events=events)
    return dict(days=days, additions=basket, benchmark=benchmark, **extra,
                difference=basket["net_return"]-benchmark["net_return"],
                sensitivity=interval is not None or strategy is not None or (holding,cost)!=(20,5))


def dispatch(studio, request):
    require(studio.source == dict(database=world_trade_dates.DEFAULT_DATABASE,
                                  quality=world_trade_dates.DEFAULT_QUALITY),
            "Stock cohorts require the default local archive")
    revision = _provenance()
    require(revision == studio.startup_provenance and not revision["dirty"], "Restart from a clean revision")
    action = request.get("action")
    if action == "inventory":
        require(len(request) == 1, "No inventory options")
        studio.stock_rows = {}
        rows = inventory()
        require(tuple(r["effective"] for r in rows) == SESSIONS and _provenance() == revision,
                "Incomplete calendar or changed checkout")
        studio.stock_rows = {row["effective"]:row for row in rows}
        from quantlab.stock_membership_events import membership_events
        return dict(events=membership_events("2025-12-31")["events"], rows=[{k:r[k] for k in ("effective","symbols","state","reasons")} for r in rows])
    required = {"action","effective","holding","cost"}
    require(action == "run" and (set(request)==required or
            (set(request)==required|{"strategy"} and request["strategy"] is not None)), "Invalid stock request")
    row = getattr(studio, "stock_rows", {}).get(request["effective"])
    require(row is not None, "Load the calendar and select a reviewed date")
    result = calculate(row, request["holding"], request["cost"], request.get("strategy"))
    folder = explore_variants._folder(studio.root / "stock-cohorts", create=True)
    packet = dict(schema=1, research_authorized=False, revision=revision, lineage=pilot_projection.LINEAGE,
                  request=request, evidence=row, result=result)
    require(_provenance() == revision, "Checkout changed during calculation")
    key = explore_studies._put(folder, packet)
    saved = explore_studies._get(folder, key)
    replay = verify_packet(saved)
    return dict(receipt=key, result=replay)


def verify_packet(saved):
    request, evidence = saved["request"], saved["evidence"]
    require(set(request) == {"action","effective","holding","cost"} or
            (set(request) == {"action","effective","holding","cost","strategy"} and request["strategy"] is not None),
            "Invalid saved settings")
    require(saved["schema"] == 1 and saved["research_authorized"] is False
            and saved["lineage"] == pilot_projection.LINEAGE
            and request["action"] == "run" and request["effective"] == evidence["effective"]
            and request["effective"] in SESSIONS, "Mismatched study receipt")
    from quantlab.stock_notices import NOTICES
    notice = NOTICES[request["effective"]]
    require(notice["verified"] is True and evidence["symbols"] == notice["added"]
            and evidence.get("source") == notice["source"] and evidence.get("announced") == notice["announced"]
            and evidence.get("receipt_lineage") == saved["lineage"]
            and evidence.get("research_authorized") is False
            and set(evidence.get("evidence", {})) == {*notice["added"], "SPY"},
            "Saved cohort does not match the dated evidence")
    from quantlab.stock_cohort_runner import IDENTITIES
    from quantlab.dated_additions import EVIDENCE, EFFECTIVE
    for symbol,identity in evidence["evidence"].items():
        if symbol in EVIDENCE and request["effective"] == EFFECTIVE:
            _,venue,isin,share,*_ = EVIDENCE[symbol]
            require(identity.get("eligible") is True and identity.get("effective")==EFFECTIVE,
                    "Ineligible pilot identity")
        else:
            day,_,venue,isin,share,known,*_ = IDENTITIES[symbol]
            require((symbol=="SPY" or day==request["effective"]) and identity.get("known_by")==known
                    and known < notice["announced"], "Wrong identity date")
        require(tuple(identity.get(k) for k in ("ticker","venue","isin","share_class"))==
                (symbol,venue,isin,share),"Saved identity changed")
    replay = calculate(evidence, request["holding"], request["cost"], request.get("strategy"))
    require(json_bytes(replay) == json_bytes(saved["result"]), "Saved calculation failed replay")
    return replay
