"""Combine a user-weighted core and ranked strategy at each Lab fill."""
import numpy as np

from quantlab import etf_blend, etf_multiasset
from quantlab.historian import require


def run(plan, simulate):
    spec, mix = plan["settings"], plan["portfolio"]
    require(type(mix) is dict and set(mix)=={"method","weights","tactical_pct"}
            and not {"risk","trial"}.intersection(plan), "Choose a single portfolio configuration")
    require(spec["cap_pct"]==100 and spec["cash_pct"]==0, "Use uncapped sizing for a portfolio mix")
    names = plan["symbols"]
    diagnostics = []

    def core(history):
        return etf_multiasset.allocate(names, history, mix["weights"], mix["method"])

    def adjust(history, target, picked, signal, fill):
        anchor = core(history)
        diagnostics.append(dict(signal=signal,fill=fill,
                                **etf_blend.diagnostics(anchor,target,mix["tactical_pct"])))
        return etf_blend.combine(anchor,target,mix["tactical_pct"])

    result = simulate(spec,adjust)
    # The underlying engine computes marginal risk on the ranked sleeve only.
    for row in result["rebalances"]:
        row["counts"]["invested"] = sum(p["weight"]>0 for p in row["positions"])
        for position in row["positions"]:
            position["risk"] = None
    tactical = simulate(spec)
    static = simulate(spec,lambda history,*_:core(history))
    for sleeve in (tactical,static):
        require(result["days"]==sleeve["days"], "Mismatched portfolio dates")
    for pct,sleeve in ((0,static),(100,tactical)):
        if mix["tactical_pct"]==pct:
            require(np.allclose(result["wealth"]["strategy"],sleeve["wealth"]["strategy"],
                                atol=1e-8,rtol=0), "Endpoint allocation differs")
    result["portfolio"] = dict(core=static["accounts"]["strategy"],
                               tactical=tactical["accounts"]["strategy"], signals=diagnostics)
    return result
