"""Weekly close versus an inclusive trailing mean."""

from collections.abc import Sequence
from decimal import Decimal, localcontext

from quantlab.contracts import DecisionSession, EvaluationSettings, SessionBar, SignalDecision


def trend_decisions(
    bars: Sequence[SessionBar], schedule: Sequence[DecisionSession], settings: EvaluationSettings,
) -> tuple[SignalDecision, ...]:
    spy = [row for row in bars if row.symbol == settings.signal_symbol]
    indices = {row.session: index for index, row in enumerate(spy)}
    decisions = []
    for decision in schedule:
        end = indices[decision.signal_session] + 1
        if end < settings.lookback_sessions:
            raise ValueError(f"Insufficient SPY warm-up for {decision.signal_session}")
        window = spy[end - settings.lookback_sessions:end]
        close = window[-1].adjusted_close
        with localcontext() as context:
            prices = [row.adjusted_close for row in window]
            context.prec = max(price.adjusted() for price in prices) - min(
                price.as_tuple().exponent for price in prices
            ) + len(str(len(window))) + 2
            total = sum((row.adjusted_close for row in window), Decimal(0))
            target = settings.signal_symbol if close * len(window) > total else settings.defensive_symbol
            context.prec = max(context.prec, 50)
            mean = total / len(window)
        decisions.append(SignalDecision(
            decision, close, mean, target, tuple(row.adjusted_source for row in window),
        ))
    return tuple(decisions)
