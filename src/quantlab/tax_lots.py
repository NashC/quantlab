"""Synthetic fixed-share orders with separate cash distributions and illustrative taxes."""

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Context, Decimal, Inexact, localcontext

from quantlab.codec import json_bytes

ZERO = Decimal(0)


@dataclass(frozen=True)
class Close:
    prices: Mapping[str, Decimal]
    trades: Mapping[str, Decimal] = field(default_factory=dict)
    distributions: Mapping[str, Decimal] = field(default_factory=dict)


@dataclass(frozen=True)
class Lot:
    opened: int
    units: Decimal
    unit_cost: Decimal


@dataclass(frozen=True)
class Rates:
    distribution: Decimal
    gain: Decimal
    mature_gain: Decimal
    mature_after: int


def _amount(value):
    if (not isinstance(value, Decimal) or not value.is_finite()
            or not -12 <= value.as_tuple().exponent <= 15 or value.copy_abs() >= 10**15):
        raise ValueError("Use finite Decimal amounts below 10^15 with at most 12 decimal places")
    return value


def _values(data, symbols, *, positive=False, signed=False):
    if not isinstance(data, Mapping) or not data.keys() <= symbols:
        raise ValueError("Expected a mapping within the opening universe")
    for x in data.values():
        _amount(x)
        if (not signed and x < ZERO) or (positive and x == ZERO):
            raise ValueError("Use positive prices and nonnegative distributions")


def _tax(gain, age, rates):
    rate = rates.mature_gain if age >= rates.mature_after else rates.gain
    return max(gain, ZERO) * rate


def _sell(symbol, lots, quantity, price, rates, step, method, fee_rate):
    if method == "highest_basis":
        lots.sort(key=lambda lot: (-lot.unit_cost, lot.opened))
    sales = []
    while quantity:
        if not lots:
            raise ValueError("Cannot sell more shares than held")
        lot = lots.pop(0)
        used = min(quantity, lot.units)
        fee = used * price * fee_rate
        proceeds = used * price - fee
        gain = proceeds - used * lot.unit_cost
        sales.append(dict(symbol=symbol, opened=lot.opened, units=used,
                          basis=used * lot.unit_cost, proceeds=proceeds, sale_fee=fee,
                          gain=gain, tax=_tax(gain, step - lot.opened, rates)))
        if lot.units > used:
            lots.insert(0, Lot(lot.opened, lot.units - used, lot.unit_cost))
        quantity -= used
    return sales


def simulate(closes: Sequence[Close], *, starting_cash: Decimal, rates: Rates, method="fifo", fee_bps=ZERO):
    """Compare fixed quantities. Prices exclude distributions. All taxes leave cash immediately."""
    with localcontext(Context(prec=96)) as context:
        context.traps[Inexact] = True
        if not ZERO <= _amount(fee_bps) < 10_000:
            raise ValueError("Expected trading charges in [0, 10000) basis points")
        fee_rate = fee_bps / 10_000
        if method not in ("fifo", "highest_basis") or _amount(starting_cash) <= ZERO:
            raise ValueError("Expected positive starting cash and a supported lot order")
        if (not isinstance(rates, Rates) or type(rates.mature_after) is not int or rates.mature_after < 1
                or any(not ZERO <= _amount(x) <= 1 for x in (rates.distribution, rates.gain, rates.mature_gain))):
            raise ValueError("Rates must be fractions in [0, 1] and maturity a positive session count")
        if not isinstance(closes, Sequence) or not closes or not isinstance(closes[0], Close):
            raise ValueError("Expected at least one synthetic close")
        opening = closes[0].prices
        if (not isinstance(opening, Mapping) or not opening
                or any(not isinstance(s, str) or not s.strip() for s in opening)):
            raise ValueError("Expected named assets")
        symbols = sorted(opening)
        book = {s: [] for s in symbols}
        cash = pretax = starting_cash
        realized = income = paid = cumulative_fees = ZERO
        ledger = []
        for step, row in enumerate(closes):
            if not isinstance(row, Close):
                raise ValueError("Expected a synthetic close")
            _values(row.prices, book.keys(), positive=True)
            if len(row.prices) != len(book):
                raise ValueError("Prices must cover every symbol at every close")
            _values(row.trades, book.keys(), signed=True)
            _values(row.distributions, book.keys())
            held = {s: sum((lot.units for lot in book[s]), ZERO) for s in symbols}
            # Independent mark-to-market reference uses the positions before trading.
            if step:
                pretax += sum(held[s] * (row.prices[s] - closes[step - 1].prices[s]) for s in symbols)
            distribution = sum(held[s] * row.distributions.get(s, ZERO) for s in symbols)
            pretax += distribution
            income += distribution
            income_tax = distribution * rates.distribution
            cash += distribution - income_tax
            sales = []
            fees = ZERO
            for s, units in sorted(row.trades.items()):
                price = row.prices[s]
                if units > ZERO:
                    book[s].append(Lot(step, units, price * (1 + fee_rate)))
                elif units < ZERO:
                    sales.extend(_sell(s, book[s], -units, price, rates, step, method, fee_rate))
                fees += abs(units) * price * fee_rate
                cash -= units * price
            cash -= fees
            pretax -= fees
            cumulative_fees += fees
            gain = sum((sale["gain"] for sale in sales), ZERO)
            realized += gain
            gain_tax = sum((sale["tax"] for sale in sales), ZERO)
            paid += income_tax + gain_tax
            cash -= gain_tax
            if cash < ZERO:
                raise ValueError(f"Insufficient cash after taxes at close {step}")

            basis = value = exit_tax = ZERO
            for s in symbols:
                for lot in book[s]:
                    basis += lot.units * lot.unit_cost
                    value += lot.units * row.prices[s]
                    net_price = row.prices[s] * (1 - fee_rate)
                    exit_tax += _tax(lot.units * (net_price - lot.unit_cost), step - lot.opened, rates)
            exit_fees = value * fee_rate
            unrealized = value - basis
            wealth = cash + value
            if wealth + paid != pretax or pretax != starting_cash + income + realized + unrealized:
                raise ArithmeticError("Tax lot reconciliation failed")
            ledger.append(dict(
                step=step, prices=dict(row.prices), trades=dict(row.trades), distributions=dict(row.distributions),
                lots={s: tuple(book[s]) for s in symbols}, sales=sales, distribution=distribution,
                distribution_tax=income_tax, realized_gain=gain, gain_tax=gain_tax,
                cumulative_realized=realized, cumulative_distributions=income, cumulative_tax=paid,
                cash=cash, holdings=value, basis=basis, unrealized_gain=unrealized,
                fees=fees, cumulative_fees=cumulative_fees, gross_wealth=pretax + cumulative_fees,
                pretax_wealth=pretax, after_tax_wealth=wealth, hypothetical_exit_fees=exit_fees,
                hypothetical_exit_tax=exit_tax, liquidation_wealth=wealth - exit_tax - exit_fees,
            ))
        return dict(method=method, rates=rates, fee_bps=fee_bps, starting_cash=starting_cash, ledger=ledger)


def demo(*, fee_bps=ZERO):
    d = Decimal
    rows = [
        Close({"A": d(100), "B": d(50)}, {"A": d(5), "B": d(4)}),
        Close({"A": d(120), "B": d(48)}, {"A": d(2)}, {"B": d("0.5")}),
        Close({"A": d(125), "B": d(49)}, {"A": d(-3), "B": d(6)}, {"A": d(1)}),
        Close({"A": d(115), "B": d(52)}),
    ]
    rates = Rates(d("0.18"), d("0.24"), d("0.12"), 2)
    return dict(schema=2, synthetic=True, research_authorized=False, currency="USD", purpose="illustrative_lot_comparison",
                paths=[simulate(rows, starting_cash=d(1000), rates=rates, method=order, fee_bps=fee_bps)
                       for order in ("fifo", "highest_basis")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fee-bps", default="0", help="Illustrative charge per dollar traded in basis points")
    try:
        result = demo(fee_bps=Decimal(parser.parse_args().fee_bps))
    except (ArithmeticError, ValueError) as exc:
        parser.error(str(exc))
    print(json_bytes(result).decode(), end="")
