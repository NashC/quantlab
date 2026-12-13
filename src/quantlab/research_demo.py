"""A single synthetic walk-forward split for constrained risk parity."""

import argparse
from datetime import date
from decimal import Decimal
import sys

from quantlab.allocation import construct_allocations
from quantlab.calendar import xnys
from quantlab.codec import json_bytes
from quantlab.contracts import ValidatedDataset
from quantlab.portfolio import simulate_portfolio
from quantlab.risk_simulation import simulate_risk
from quantlab.statistical_validation import validate_grid

_SYMBOLS = ("SPY", "IEF", "BIL")
_FIT = dict(first_session=date(2022, 1, 3), last_session=date(2023, 12, 29))
_ENTRY, _END = date(2024, 1, 2), date(2024, 12, 31)
_CAP = Decimal(".60")
_GRID = (0, .5, 1)


def run_demo(dataset: ValidatedDataset) -> dict:
    """Fit all settings before measuring any of their subsequent observations."""
    calendar = xnys(_FIT["last_session"], _END)
    days = [s.date() for s in calendar.sessions_in_range(_FIT["last_session"], _END)]
    if days[:2] != [_FIT["last_session"], _ENTRY] or days[-1] != _END:
        raise ValueError("Expected entry at the first XNYS close after fitting")
    sessions = [str(d) for d in days[2:]]  # Returns start one session after entry.
    fits = {
        p: construct_allocations(
            dataset, _SYMBOLS, **_FIT, shrinkage=Decimal(str(p)),
            bounds=dict.fromkeys(_SYMBOLS, (Decimal(0), _CAP)),
        )
        for p in _GRID
    }
    mandates = {"equal_weight": fits[0].equal_weight.weights}
    mandates.update({str(p): fit.risk_parity.weights for p, fit in fits.items()})
    # Reuse the same synthetic paths across mandates for each scenario model.
    scenarios = {
        key: simulate_risk(dataset, weights, **_FIT, paths=1000, horizon=len(sessions), seed=52)
        for key, weights in mandates.items()
    }

    outcomes, returns = {}, {}
    for key, weights in mandates.items():
        portfolio = simulate_portfolio(
            dataset, weights, first_session=_ENTRY, last_session=_END,
            starting_cash_usd=Decimal(1), fee_basis_points_per_leg=Decimal(0),
        )
        outcomes[key] = dict(terminal_wealth_multiple=portfolio.ending_wealth_usd,
                             maximum_drawdown=portfolio.max_drawdown)
        returns[key] = {str(m.session): float(m.net_interval_return) for m in portfolio.ledger[1:]}
    inference = validate_grid(sessions, returns["equal_weight"], {p: returns[str(p)] for p in _GRID})
    return dict(
        synthetic=True, research_authorized=False, snapshot_sha256=dataset.manifest.snapshot_sha256,
        fit=_FIT.copy(), cap=_CAP, benchmark="equal_weight", variant="risk_parity",
        parameter="covariance_shrinkage", entry=_ENTRY, through=_END, scenarios=scenarios,
        observed=outcomes, inference=inference,
    )


def main():
    from quantlab.dashboard.builder import synthetic_dataset

    argparse.ArgumentParser(description=__doc__).parse_args()
    sys.stdout.buffer.write(json_bytes(run_demo(synthetic_dataset())))


if __name__ == "__main__":
    main()
