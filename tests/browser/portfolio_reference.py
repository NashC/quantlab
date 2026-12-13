"""Provide the Node suite with the page inputs and independent Decimal ledger targets."""

from decimal import Decimal
from sys import stdout

from quantlab.codec import json_bytes
from quantlab.dashboard.builder import portfolio_data, synthetic_dataset
from quantlab.portfolio import Rebalance, simulate_portfolio


def cases():
    dataset = synthetic_dataset()
    symbols = sorted({bar.symbol for bar in dataset.bars})
    # Asymmetric fractional positions and zeros catch symbol order and unit mistakes.
    weights = dict.fromkeys(symbols, Decimal(0))
    weights.update(SPY=Decimal(".3501"), BIL=Decimal(".0999"), TLT=Decimal(".25"), GLD=Decimal(".3"))
    for frequency, fee in zip(Rebalance, ("5", "12.34", "100", "0"), strict=True):
        result = simulate_portfolio(dataset, weights, frequency=frequency, fee_basis_points_per_leg=Decimal(fee))
        fees = turnover = Decimal(0)
        ledger = []
        for mark in result.ledger:
            fees += mark.fees_usd
            turnover += mark.turnover
            ledger.append([mark.session, float(mark.wealth_after_fees_usd), float(mark.drawdown),
                           float(turnover), float(fees), mark.action, float(mark.wealth_before_fees_usd),
                           float(mark.traded_usd), float(mark.fees_usd), float(mark.turnover)])
        yield dict(settings=dict(weights=list(map(float, weights.values())), frequency=frequency,
                                 fee=float(fee), cash=float(result.starting_cash_usd)),
                   ledger=ledger, cagr=float(result.cagr), maxDrawdown=float(result.max_drawdown))


if __name__ == "__main__":
    stdout.buffer.write(json_bytes(dict(data=portfolio_data(), cases=list(cases()))))
