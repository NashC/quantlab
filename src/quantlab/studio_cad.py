"""Toronto CAD rehearsal. Only generated prices may reach the ledger."""
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from hashlib import sha256

from quantlab import studio_international as pilot
from quantlab.historian import require


def preflight(history):
    """Recheck the Toronto source without granting permission to score it."""
    report = pilot.assess(history)
    days = pilot.sessions()
    # Pin the rehearsal schedule to detect even equal-count calendar revisions.
    require(sha256("\n".join(days).encode()).hexdigest() ==
            "95c551c2bae4547d01aefab9a83624c939094de3dec8be5f0028912b7e50f863"
            and len(days) == 252 and days == sorted(set(days))
            and days[0] == "2024-12-31" and days[-1] == "2025-12-31",
            "Unexpected XTSE calendar")
    return dict(report, calendar_sessions=days,
                ledger_status="SYNTHETIC_ONLY" if report["price_and_cash_checks"] == "PASSED"
                else "SOURCE_BLOCKED")


def _fixture():
    """A flat economic path. Every ex-date close falls by exactly the cash amount."""
    prices = []
    with localcontext(Context(prec=40)):
        price = Decimal(100)
        for day in pilot.sessions():
            price -= Decimal(pilot.CASH.get(day, "0"))
            prices.append(dict(session=day, open_price=str(price), close_price=str(price),
                               adjusted_close="100", low=str(price), high=str(price), volume="1"))
    payments = [dict(ex_date=day, currency="CAD", original_amount=value)
                for day, value in pilot.CASH.items()]
    return dict(market="TO", code="XIU", listing=dict(venue="TO", currency="CAD",
                isin="CA46428D1087", asset_class="ETF", population="active"),
                screen_status="SCREENED", rejected_rows=[], exclusions=[], source_findings=[],
                prices=prices, distributions=payments, splits=[],
                receipts=[dict(kind=kind, intake_state="STORED", source_rows=count)
                          for kind, count in (("eod",len(prices)), ("div",len(payments)), ("splits",0))])


def _text(value):
    with localcontext(Context(prec=40)):
        return format(Decimal(value.numerator) / value.denominator, "f")


def rehearse(targets_bp, fee_bp=5):
    """Set exposure on liquid capital at the next XTSE close, retaining unpaid claims."""
    require(type(fee_bp) is int and 0 <= fee_bp < 10000, "Invalid CAD fee")
    history = _fixture()
    report = preflight(history)
    require(report["ledger_status"] == "SYNTHETIC_ONLY", "Synthetic Toronto source failed")
    days = report["calendar_sessions"]
    require(type(targets_bp) is dict and set(targets_bp) <= set(days[:-1])
            and all(type(t) is int and 0 <= t <= 10000 for t in targets_bp.values()),
            "Expected long-only basis points with a next XTSE session")
    prices = {r["session"]:Fraction(r["close_price"]) for r in history["prices"]}
    actions = {r["ex_date"]:Fraction(r["cad_per_share"]) for r in report["actions"]}
    rate = Fraction(fee_bp, 10000)
    cash = previous = Fraction(10000)
    shares = claims = costs = Fraction(0)
    rows = []
    for signal, day in zip(days, days[1:]):
        price = prices[day]
        accrued = shares * actions.get(day, 0)
        claims += accrued
        holding = shares * price
        trade = Fraction(0)
        if signal in targets_bp:
            weight = Fraction(targets_bp[signal], 10000)
            gap = weight * (cash + holding) - holding
            # Post-cost target solves holding + trade = weight * (liquid - fee).
            trade = gap / (1 + weight * rate if gap >= 0 else 1 - weight * rate)
        fee = abs(trade) * rate
        costs += fee
        cash -= trade + fee
        old = shares
        shares += trade / price
        value = cash + claims + shares * price
        require(min(cash, shares, claims) >= 0 and
                value == previous + old*(price-prices[signal]) + accrued - fee,
                "CAD ledger failed to reconcile")
        rows.append(dict(day=day, signal=signal if signal in targets_bp else None,
                         shares=_text(shares), cash_cad=_text(cash), trade_cad=_text(trade),
                         fee_cad=_text(fee), accrued_cad=_text(accrued),
                         receivable_cad=_text(claims), value_cad=_text(value)))
        previous = value
    return dict(synthetic=True, research_authorized=False, performance_enabled=False,
                calendar="XTSE", calendar_version=report["calendar_version"], currency="CAD",
                initial_cad="10000", fee_bp=fee_bp, costs_cad=_text(costs), rows=rows)
