"""Combine a user-weighted core and ranked strategy at each Lab fill."""
import numpy as np

from quantlab import etf_blend, etf_multiasset
from quantlab.historian import require


def run(plan, simulate):
    spec, mix = plan["settings"], plan["portfolio"]
    optimized = type(mix) is dict and mix.get("method") in ("min_variance","risk_parity")
    expected = {"method","symbols","cap","tactical_pct"} if optimized else {"method","weights","tactical_pct"}
    require(type(mix) is dict and set(mix)==expected
            and not {"risk","trial"}.intersection(plan), "Choose a single portfolio configuration")
    require(spec["cap_pct"]==100 and spec["cash_pct"]==0, "Use uncapped sizing for a portfolio mix")
    names = plan["symbols"]
    diagnostics = []

    if optimized:
        from quantlab.etf_optimize import optimize
        codes = mix["symbols"]
        require(type(codes) is list and 2<=len(codes)<=30 and all(type(s) is str for s in codes)
                and sorted(set(codes))==codes and set(codes)<=set(names),
                "Choose 2–30 distinct selected ETFs for optimization")
        columns = [names.index(s) for s in codes]

    cached = {}

    def core(history,signal):
        if optimized:
            out = np.zeros(len(names))
            if signal not in cached:
                cached[signal] = optimize(history[:,columns],mix["method"],mix["cap"])
            out[columns] = cached[signal]
            return out
        return etf_multiasset.allocate(names, history, mix["weights"], mix["method"])

    def adjust(history, target, picked, signal, fill):
        anchor = core(history,signal)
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
    static = simulate(spec,lambda history,target,picked,signal,fill:core(history,signal))
    for sleeve in (tactical,static):
        require(result["days"]==sleeve["days"], "Mismatched portfolio dates")
    for pct,sleeve in ((0,static),(100,tactical)):
        if mix["tactical_pct"]==pct:
            require(np.allclose(result["wealth"]["strategy"],sleeve["wealth"]["strategy"],
                                atol=1e-8,rtol=0), "Endpoint allocation differs")
    result["portfolio"] = dict(core=static["accounts"]["strategy"],
                               tactical=tactical["accounts"]["strategy"], signals=diagnostics)
    return result
