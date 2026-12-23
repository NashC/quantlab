"""Local scheduled-addition comparisons on the reviewed receipt prefix."""
from datetime import date, timedelta
from decimal import Decimal
from quantlab.stock_cohort_runner import SESSIONS
from quantlab.explore import sessions_for

from quantlab import additions_pilot, explore_studies, explore_variants, pilot_projection, world_trade_dates
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.lineage import _provenance


def inventory():
    from quantlab.stock_cohort_runner import run
    return run()


def calculate(row, holding, cost):
    require(row["state"] == "COMPLETE" and len(row["days"]) == 22, "Cohort has unresolved evidence")
    require(type(holding) is int and 1 <= holding <= 20 and type(cost) is int and 0 <= cost <= 100,
            "Use 1–20 trading intervals and 0–100 whole basis points")
    symbols = row["symbols"]
    days = row["days"][:holding+2]
    first = date.fromisoformat(row["effective"])
    require(row["days"] == sessions_for(first, first+timedelta(days=45))[:22], "Invalid exchange calendar")
    require(len(days) == holding+2 and days[0] == row["effective"] and days == sorted(set(days))
            and all(len(v) == 22 for v in row["prices"].values())
            and "SPY" not in symbols and set(row["prices"]) == {*symbols, "SPY"}, "Incomplete cohort")
    prices = {k: [Decimal(str(x)) for x in v[:len(days)]] for k,v in row["prices"].items()}
    fee = Decimal(cost) / 10000
    basket = additions_pilot.account(prices, symbols, days, fee=fee)
    benchmark = additions_pilot.account(prices, ["SPY"], days, fee=fee)
    return dict(days=days, additions=basket, benchmark=benchmark,
                difference=basket["net_return"]-benchmark["net_return"],
                sensitivity=(holding,cost)!=(20,5))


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
        return dict(rows=[{k:r[k] for k in ("effective","symbols","state","reasons")} for r in rows])
    require(action == "run" and set(request) == {"action","effective","holding","cost"}, "Invalid stock request")
    row = getattr(studio, "stock_rows", {}).get(request["effective"])
    require(row is not None, "Load the calendar and select a reviewed date")
    result = calculate(row, request["holding"], request["cost"])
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
    require(saved["schema"] == 1 and saved["research_authorized"] is False
            and saved["lineage"] == pilot_projection.LINEAGE
            and request["action"] == "run" and request["effective"] == evidence["effective"]
            and request["effective"] in SESSIONS, "Mismatched study receipt")
    replay = calculate(evidence, request["holding"], request["cost"])
    require(json_bytes(replay) == json_bytes(saved["result"]), "Saved calculation failed replay")
    return replay
