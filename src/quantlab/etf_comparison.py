"""Opt-in paired comparisons using one qualified ETF matrix and one fill schedule."""
import numpy as np

from quantlab import etf_concentration, etf_exposures, etf_limits, etf_loss
from quantlab.archive_engine import _scores
from quantlab.historian import require

RANKINGS = ("momentum", "low_volatility", "risk_adjusted")


def validate(controls):
    etf_limits.validate(controls)
    require(set(controls) == {"asset_cap", "flagged_cap", "correlation"}, "Unexpected limit")


def compare(plan, packet, values, simulate):
    spec, controls, names = plan["settings"], plan["risk"], plan["symbols"]
    validate(controls)
    require(spec["top_n"] > 0, "Choose a ranking and top funds to compare strategies")
    items = {r["code"]:r for r in packet["instruments"]}
    labels = [etf_exposures.classify(items[s]) for s in names]
    results = []
    for ranking in RANKINGS:
        settings = dict(spec, ranking=ranking)

        history_rows, cash = [], []

        def adjust(history, target, picked, decision, fill):
            # select() may skip sorting when all candidates fit the requested count.
            if controls["correlation"] and len(picked):
                indices = np.sort(picked)
                scores = _scores(history[-settings["lookback"]:, indices], ranking)
                picked = indices[np.argsort(-scores.round(12), kind="stable")]
            tags = [labels[i] for i in picked]
            window = history[:, picked]
            weights = target[picked]
            reduced = etf_limits.constrain(window, weights.copy(), tags, controls) if len(picked) else weights
            require(np.all(reduced <= weights+1e-12), "Limits increased an allocation")
            out = target.copy()
            out[picked] = reduced
            cash.append(max(0., 1-float(out.sum())))
            if ranking == spec["ranking"]:
                history_rows.append(dict(decision=decision, fill=fill,
                                         **etf_concentration.measure(window, reduced, tags)))
            return out

        selected = ranking == spec["ranking"]
        variant = simulate(settings, adjust)
        baseline = (variant if controls == dict(asset_cap=100, flagged_cap=100, correlation=0)
                    else simulate(settings))
        require(variant["days"] == baseline["days"] and
                variant["accounts"]["reset"] == baseline["accounts"]["reset"],
                "Comparison controls changed")
        results.append(dict(ranking=ranking, original=baseline["accounts"]["strategy"],
                            limited=variant["accounts"]["strategy"],
                            mean_cash=float(np.mean(cash)) if cash else None))
        if selected:
            main, history_selected = variant, history_rows

    loss = None
    if main["detail_stride"] == 1:
        start = packet["days"].index(plan["start"])
        loss = etf_loss.attribute(names, values[start:start+len(main["days"])-1], main,
                                  spec["fee_bp"]/10000, items)
        # Use the same category labels as the limits and the holdings view.
        loss.pop("groups")
        for row in loss["funds"]:
            row.pop("group")
    main["comparison"] = dict(rankings=results, concentration=history_selected, loss=loss,
                              classification=dict(zip(names, labels)))
    return main
