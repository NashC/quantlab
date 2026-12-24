"""Optional entry, exit and exposure rules for ranked ETF targets."""
import numpy as np

from quantlab import etf_comparison, etf_exposures, etf_limits, etf_signals
from quantlab.archive_engine import _scores
from quantlab.historian import require


def validate(builder):
    require(type(builder) is dict and set(builder) - {"limits"} ==
            {"entry", "period", "exit_drawdown", "volatility_target"}, "Invalid builder controls")
    if "limits" in builder:
        etf_comparison.validate(builder["limits"])
    require(type(builder["entry"]) is str and builder["entry"] in etf_signals.RULES,
            "Invalid entry rule")
    require(type(builder["period"]) is int and builder["period"] in etf_signals.PERIODS,
            "Invalid entry period")
    for field, maximum in (("exit_drawdown", 90), ("volatility_target", 100)):
        require(type(builder[field]) is int and 0 <= builder[field] <= maximum, f"Invalid {field}")


def run(plan, simulate, packet=None):
    """Screen already sized picks at each decision close. Withhold failed slots.

    Exit compares the current level against the high through 63 returns,
    including the opening level. Volatility uses the remaining exposure and
    zero-interest cash. Neither stage reassigns capital to surviving picks.
    """
    require(type(plan) is dict and "builder" in plan and "settings" in plan
            and not {"risk", "trial", "portfolio"}.intersection(plan),
            "Use builder rules separately from other comparison modes")
    rules = plan["builder"]
    validate(rules)
    controls = rules.get("limits")
    if controls is not None:
        require(packet is not None and "symbols" in plan, "Choose the qualified ETF sample")
        require(not controls["correlation"] or plan["settings"]["top_n"] > 0,
                "Choose a ranking and top funds for the correlation screen")
        items = {r["code"]:r for r in packet["instruments"]}
        require(all(s in items for s in plan["symbols"]), "Missing ETF classification inputs")
        labels = [etf_exposures.classify(items[s]) for s in plan["symbols"]]
    constrained = 0
    cash = []
    filtered = scaled = 0

    def adjust(history, target, picked, decision, fill):
        nonlocal filtered, scaled, constrained
        out = target.copy()
        window = history[:, picked]
        passed = etf_signals.eligible(window, rules["entry"], rules["period"])
        recent = window[-63:]
        if rules["exit_drawdown"]:
            # Each suffix gives the gain from one earlier close to today's close.
            worst = np.log1p(recent[::-1]).cumsum(axis=0).min(axis=0)
            drawdown = -np.expm1(np.minimum(worst, 0.))
            passed &= drawdown.round(12) < rules["exit_drawdown"] / 100
        filtered += int(np.count_nonzero(~passed))
        out[picked[~passed]] = 0.
        if controls is not None and np.any(out>0):
            indices = picked[passed & (out[picked]>0)]
            if controls["correlation"]:
                # Selection can skip sorting when the requested count fits every fund.
                indices = np.sort(indices)
                settings = plan["settings"]
                scores = _scores(history[-settings["lookback"]:, indices], settings["ranking"])
                indices = indices[np.argsort(-scores.round(12), kind="stable")]
            prior = out[indices]
            reduced = etf_limits.constrain(history[:, indices], prior,
                                           [labels[j] for j in indices], controls)
            require(np.all(reduced <= prior), "Limits increased an allocation")
            constrained += int(np.any(reduced < prior))
            out[indices] = reduced
        if rules["volatility_target"] and passed.any():
            portfolio = recent @ out[picked]
            # Center before computing dispersion to keep constant paths exactly flat.
            sigma = float((portfolio - portfolio[0]).std(ddof=1) * np.sqrt(252))
            require(np.isfinite(sigma), "Invalid ETF portfolio volatility")
            limit = rules["volatility_target"] / 100
            if sigma > limit:
                out *= limit / sigma
                scaled += 1
        cash.append(max(0., 1. - float(out.sum())))
        return out

    result = simulate(plan["settings"], adjust)
    result["builder"] = dict(mean_cash=float(np.mean(cash)) if cash else None,
                             filtered=filtered, scaled=scaled)
    if controls is not None:
        result["builder"]["constrained"] = constrained
    return result
