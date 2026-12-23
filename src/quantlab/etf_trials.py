"""Opt-in strategy comparisons on a single dated matrix and fill schedule."""
import numpy as np

from quantlab import (archive_engine, etf_cash_match, etf_comparison, etf_dated,
                      etf_exposures, etf_groups, etf_replace, etf_limits, etf_signals, etf_walk)
from quantlab.historian import require


def run(plan, packet, returns, spy, simulate):
    spec, trial = plan["settings"], plan["trial"]
    require("risk" not in plan and type(trial) is dict and set(trial)-{"execution"}=={"rule","period","limits"} and trial.get("execution",True) is True,
            "Expected one strategy trial")
    require(spec["ranking"] == "momentum" and spec["top_n"] > 0 and spec["benchmark"] == "SPY"
            and spec["allocation"] == "equal" and spec["delay"] == 1 and spec["cap_pct"] == 100
            and not any(spec[k] for k in ("sma","positive","cash_pct","max_drawdown","max_volatility",
                                          "min_dollar_volume")), "Use equal-weight momentum, SPY and one-session delay")
    extended = "execution" in trial
    if extended:
        from quantlab import etf_execution, etf_dated_extra
    targets = {"original":{}}
    limits = trial["limits"]
    etf_comparison.validate(limits)
    names, days = plan["symbols"], packet["days"]
    start = days.index(plan["start"])
    end = days.index(plan["end"])
    items = {r["code"]:r for r in packet["instruments"]}
    tags = [etf_exposures.classify(items[name]) for name in names]
    base = simulate(spec)
    paths = dict(benchmark=base["wealth"]["benchmark"], original=base["wealth"]["strategy"])
    rows = {}
    evidence = []
    screens = {}
    fills = {day:i for i,day in enumerate(base["days"])}
    for mode in ("screened","limited","replacement","diversified"):
        targets[mode] = {}
        schedule = []
        counts = []

        def adjust(history, target, picked, decision, fill):
            if decision not in screens:
                passed = etf_signals.eligible(history,trial["rule"],trial["period"])
                scores = archive_engine._scores(history[-spec["lookback"]:],"momentum")
                order = np.argsort(-scores.round(12),kind="stable")
                require(np.array_equal(np.sort(order[:spec["top_n"]]),np.sort(picked)),
                        "Trial ranking differs from the original strategy")
                screens[decision] = passed, order[passed[order]]
            passed, order = screens[decision]
            labels = [tags[i] for i in order]
            out = np.zeros_like(target)
            if mode == "screened":
                out = target * passed
            elif len(order):
                if mode == "limited":
                    out[order] = etf_limits.constrain(history[:,order],target[order],labels,limits)
                else:
                    choose = etf_replace.select if mode == "replacement" else etf_groups.diversify
                    out[order] = choose(history[:,order],labels,spec["top_n"],limits)
            if extended:
                targets[mode][fills[fill]] = out.copy()
                if mode == "screened":
                    targets["original"][fills[fill]] = target.copy()
            invested = min(1.,float(out.sum()))
            schedule.append((fills[fill],target.copy(),invested))
            held = np.flatnonzero(out)
            counts.append(len(held))
            if mode == "screened":
                documented = {}
                for i in held:
                    label = (etf_dated_extra if extended else etf_dated).classify(items[names[i]],decision)
                    if label["reviewed"]:
                        documented[names[i]] = label
                evidence.append(dict(signal=decision, held=len(held), documented=documented))
            return out

        result = simulate(spec,adjust)
        if mode == "screened":
            main = result
        paths[mode] = result["wealth"]["strategy"]
        matched = etf_cash_match.match(base["days"],returns[start:end],schedule,spec["fee_bp"])
        spy_schedule = [(i,np.ones(1),fraction) for i,_,fraction in schedule]
        market = etf_cash_match.match(base["days"],spy[start:end,None],spy_schedule,spec["fee_bp"])
        rows[mode] = dict(account=result["accounts"]["strategy"], matched=matched, market=market,
                          mean_cash=float(np.mean([1-f for _,_,f in schedule])),
                          mean_held=float(np.mean(counts)))
    main["trial"] = dict(rows=rows, original=base["accounts"]["strategy"],
                         walk=etf_walk.evaluate(base["days"],paths), evidence=evidence)
    if extended:
        main["trial"]["execution"] = etf_execution.execute(
            base["days"],returns[start:end],spy[start:end],targets,main["trial"]["walk"]["folds"],
            spec["fee_bp"],names.index("BIL") if "BIL" in names else None)
    return main
