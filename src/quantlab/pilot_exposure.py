"""P46.4 Measure how much of the modeled trading the pilot can explain."""

from decimal import Context, Decimal as D, localcontext
from quantlab.historian import require
from quantlab.quote_plan_report import NAMES
from quantlab.strategy_audit import _same


def evaluate(targets, coverage, observations):
    require(coverage.keys() == NAMES.keys(), "Unexpected P45 portfolios")
    lookup = {(r["symbol"], r["session"]): r for r in observations}
    require(len(lookup) == len(observations), "Duplicate pilot observation")
    seen = set()
    with localcontext(Context(prec=90)):
        totals = {name: dict(orders=0, eligible=0, pilot=0, matched=0, gross=D(0),
                             since_2016=D(0), requested=D(0), covered=D(0), cost=D(0))
                  for name in NAMES}
        for t in targets:
            key = t["symbol"], t["session"]
            require(key not in seen, "Duplicate P45 target")
            seen.add(key)
            obs = lookup.get(key)
            for name, trade in t["orders"].items():
                size = abs(D(trade))
                stats = totals[name]
                stats["orders"] += 1
                stats["gross"] += size
                if t["session"] >= "2016-01-01":
                    stats["eligible"] += 1
                    stats["since_2016"] += size
                if obs is None:
                    continue
                stats["pilot"] += 1
                stats["requested"] += size
                if obs["state"] == "MATCHED":
                    bid, ask = D(obs["bid"]), D(obs["ask"])
                    require(0 < bid <= ask, "Invalid selected quote")
                    stats["matched"] += 1
                    stats["covered"] += size
                    stats["cost"] += size * (ask-bid) / (ask+bid)
        require(lookup.keys() <= seen, "Unknown pilot target")
        for name, stats in totals.items():
            _same(coverage[name]["gross"], stats["gross"], "P45 denominator")
            require(stats["orders"] == coverage[name]["tickets"] and stats["gross"] > 0,
                    "Changed P45 order count")
            cost = stats.pop("cost")
            stats["half_spread_bp"] = str(10000*cost/stats["covered"]) if stats["matched"] else None
        return {name: {k:str(v) if isinstance(v,D) else v for k,v in stats.items()}
                for name,stats in totals.items()}
