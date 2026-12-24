"""Optional entry, exit and exposure rules for ranked ETF targets."""
import numpy as np

from quantlab import etf_signals
from quantlab.historian import require


def validate(builder):
    require(type(builder) is dict and set(builder) ==
            {"entry", "period", "exit_drawdown", "volatility_target"}, "Invalid builder controls")
    require(type(builder["entry"]) is str and builder["entry"] in etf_signals.RULES,
            "Invalid entry rule")
    require(type(builder["period"]) is int and builder["period"] in etf_signals.PERIODS,
            "Invalid entry period")
    for field, maximum in (("exit_drawdown", 90), ("volatility_target", 100)):
        require(type(builder[field]) is int and 0 <= builder[field] <= maximum, f"Invalid {field}")


def run(plan, simulate):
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
    cash = []
    filtered = scaled = 0

    def adjust(history, target, picked, decision, fill):
        nonlocal filtered, scaled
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
    return result
