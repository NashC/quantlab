"""Fixed ranking and sizing comparisons on the same discovery sessions."""
import numpy as np

from quantlab import etf_impact, archive_engine, archive_strategy, etf_builder, etf_comparison
from quantlab.historian import require


def _row(result, key, model, fee):
    account = result["accounts"][key]
    path = np.asarray(result["wealth"][key])
    require(len(path) >= 3, "Allow at least two daily returns for volatility")
    volatility = float((path[1:]/path[:-1]-1).std(ddof=1)*np.sqrt(252))
    require(np.isfinite(volatility), "Invalid portfolio volatility")
    return dict(model=model, start=result["days"][0], end=result["days"][-1],
                fee_bp=fee, cagr=account["cagr"], drawdown=account["max_drawdown"],
                volatility=volatility, turnover=account["turnover"],
                cost=account["cost"], ending_wealth=account["ending_wealth"])


def analyze(plan, packet, values, volume, benchmark, *, include_paths=False):
    """Hold the saved date, delay, costs and custom rules fixed for every variant."""
    require(plan["end"] <= "2020-12-31" and not {"portfolio","risk","trial"}.intersection(plan),
            "Choose a standard or custom discovery strategy through 2020")
    names, spec = plan["symbols"], plan["settings"]
    archive_engine.validate_settings(spec,len(names))
    require(spec["top_n"] > 0, "Choose ranked funds to compare combinations")
    window = plan["start"], plan["end"]
    fee = spec["fee_bp"]
    days = packet["days"]
    require(days.index(window[1])-days.index(window[0])>=2, "Choose at least three sessions")

    def simulate(settings, adjust=None):
        return archive_strategy.simulate(days,names,values,settings,volume,benchmark,
                                         window=window,adjust=adjust)

    def funding(summary, result):
        if include_paths and len(result["rebalances"])==result["fills"]:
            summary["funding"]=etf_impact.sleeve(plan,packet,result)

    rows = []
    baseline = None
    for ranking in etf_comparison.RANKINGS:
        for sizing in ("equal","inverse_volatility"):
            model = ranking.replace("_"," ").capitalize()+" · "+sizing.replace("_"," ")
            settings = dict(spec,ranking=ranking,allocation=sizing)
            try:
                if "builder" in plan:
                    result = etf_builder.run(dict(plan,settings=settings),simulate,packet)
                else:
                    result = simulate(settings)
                summary = _row(result,"strategy",model,fee)
            except (ValueError,ArithmeticError) as error:
                rows.append(dict(model=model,error=str(error)))
                continue
            funding(summary,result)
            if baseline is None:
                baseline = result
            require(result["days"] == baseline["days"] and
                    result["accounts"]["reset"] == baseline["accounts"]["reset"],
                    "Comparison sessions or liquidity controls changed")
            rows.append(summary)

    # Preserve the original liquidity screen for equal-weight accounts. The
    # fixed passive mix is a separate benchmark with no active screens.
    passive = dict(spec,allocation="equal",top_n=0,sma=0,positive=False,
                   max_volatility=0,max_drawdown=0,cap_pct=100,cash_pct=0)
    mix = None
    if {"SPY","TLT"}.issubset(names):
        def fixed(history, target, picked, decision, fill):
            target.fill(0)
            target[names.index("SPY")] = .60
            target[names.index("TLT")] = .40
            return target
        mix = simulate(passive,fixed)
    if baseline is None:
        baseline = mix or simulate(passive)
    rows.append(_row(baseline,"reset","Rebalanced equal weight",fee))
    rows.append(_row(baseline,"hold","Buy and hold",fee))
    if spec["benchmark"]:
        rows.append(_row(baseline,"benchmark",spec["benchmark"],fee))
    if mix is not None:
        rows.append(_row(mix,"strategy","60% SPY / 40% TLT",fee))
        funding(rows[-1],mix)
    for row in rows[:6]:
        if "error" not in row:
            row["vs_reset"] = row["ending_wealth"]-baseline["accounts"]["reset"]["ending_wealth"]
    return dict(rows=rows,retrospective=True,research_authorized=False)
