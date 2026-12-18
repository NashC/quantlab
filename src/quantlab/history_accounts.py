"""P29.2 continuous holdings on the screened 2008–2025 ETF panel."""

from datetime import date

from quantlab import equity_mix, explore, research_engine
from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require


def sessions():
    return explore.sessions_for(date(2008, 1, 2), date(2025, 12, 31))


def evaluate(panel, targets, slip, days):
    """Enter at the first close and carry existing positions across the 2020 boundary."""
    require(isinstance(panel, dict) and panel.keys() == UNIVERSE.keys(), "Expected all twelve P29 funds")
    require(slip in ("0", "10"), "Expected extra slippage of 0 or 10 bp")
    require(days == sessions(), "Expected the full P29 XNYS calendar")
    equity_mix.verify(targets)
    for symbol, rows in panel.items():
        require(isinstance(rows, list) and len(rows) == len(days) and all(
            isinstance(row, dict) and row.get("date") == day for row, day in zip(rows, days, strict=True)
        ), f"Incorrect P29 calendar for {symbol}")

    portfolios = {key: dict(weights=weights, frequency="buy_and_hold" if key == "passive" else "monthly")
                  for key, weights in targets.items()}
    config = dict(schema=1, starting_cash_usd="10000", fee_bp="5", slippage_bp=slip,
                  benchmark="spy_80", portfolios=portfolios, rolling_sessions=252, stress=[])
    # The shared engine independently rebuilds each ledger from raw ex-date terms.
    # Keep only those ledgers. P29 measures its own intervals including entry costs.
    return research_engine.simulate(panel, config)["ledgers"]
