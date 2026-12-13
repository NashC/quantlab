"""Pre-fit the small synthetic allocation grid for the offline research lab."""

from decimal import Decimal
from itertools import product

from quantlab.allocation import construct_allocations
from quantlab.contracts import ValidatedDataset
from quantlab.research_demo import _FIT, _SYMBOLS


def build(dataset: ValidatedDataset) -> dict:
    """Keep every fit in Python so browser controls never approximate the solver."""
    floors, caps, shrinkages = (0, 10), (40, 60, 100), (0, 50, 100)
    cases = {}
    for floor, cap, shrinkage in product(floors, caps, shrinkages):
        bounds = (Decimal(floor) / 100, Decimal(cap) / 100)
        report = construct_allocations(
            dataset, _SYMBOLS, **_FIT, bounds=dict.fromkeys(_SYMBOLS, bounds),
            shrinkage=Decimal(shrinkage) / 100,
        )
        cases[f"{floor}/{cap}/{shrinkage}"] = {
            name: getattr(report, name) for name in ("equal_weight", "minimum_variance", "risk_parity")
        }
    return dict(
        snapshot_sha256=report.snapshot_sha256, symbols=_SYMBOLS, **_FIT, observations=report.observations,
        floors=floors, caps=caps, shrinkages=shrinkages, cases=cases,
    )
