"""Deterministic synthetic stress paths for the SPY, IEF and BIL labels.

These are invented nominal total returns, without probabilities or historical
calibration. Smooth and front-loaded paths share all phase endpoints. They do not model
random fluctuations or inflation-adjusted wealth.
"""

from dataclasses import dataclass
from decimal import Context, Decimal, localcontext


@dataclass(frozen=True, slots=True)
class CrisisPhase:
    name: str
    sessions: int
    targets: dict[str, Decimal]  # Simple return from the start of this phase.


@dataclass(frozen=True, slots=True)
class CrisisScenario:
    key: str
    title: str
    description: str
    phases: tuple[CrisisPhase, ...]
    front_loaded: bool
    returns: tuple[dict[str, Decimal], ...]  # One simple return per session, no opening row.

    @property
    def shock_sessions(self) -> int:
        """Length of the initial shock. Later phases can deepen the loss."""
        return self.phases[0].sessions


def _phase(name, sessions, *, SPY, IEF, BIL):
    # Assumptions in basis points over the whole phase.
    targets = {s: Decimal(bp) / 10_000 for s, bp in dict(SPY=SPY, IEF=IEF, BIL=BIL).items()}
    return CrisisPhase(name, sessions, targets)


def _scenario(key, title, description, *phases, front_loaded=False):
    rows = []
    for phase in phases:
        # Geometric interpolation keeps the compounded loss independent of
        # phase length. A rebound of the same percentage does not erase a loss.
        logs = {s: (1 + target).ln() for s, target in phase.targets.items()}
        # Hold the endpoints fixed while concentrating half the log move
        # on the first session. A delayed order can miss that first move.
        remaining = phase.sessions
        if front_loaded:
            rows.append({s: (change / 2).exp() - 1 for s, change in logs.items()})
            logs = {s: change / 2 for s, change in logs.items()}
            remaining -= 1
        daily = {s: (change / remaining).exp() - 1 for s, change in logs.items()}
        rows.extend(daily.copy() for _ in range(remaining))
    return CrisisScenario(key, title, description, phases, front_loaded, tuple(rows))


def crisis_scenarios(*, front_loaded: bool = False) -> tuple[CrisisScenario, ...]:
    """Three matched 252-session paths, each beginning with the first shock return."""
    if type(front_loaded) is not bool:
        raise ValueError("Use a boolean for front_loaded")
    with localcontext(Context(prec=50)):
        return (
            _scenario(
                "equity_crash", "Equity crash",
                "Stocks plunge as Treasuries rally. Stocks then recover in two stages.",
                _phase("Selloff", 21, SPY=-3400, IEF=500, BIL=10),
                _phase("Relief rally", 63, SPY=3200, IEF=-400, BIL=30),
                _phase("Recovery", 168, SPY=2100, IEF=100, BIL=60),
                front_loaded=front_loaded,
            ),
            _scenario(
                "inflation", "Inflation shock",
                "Higher rates hit bonds and stocks. Bill income rises as tightening continues.",
                _phase("Repricing", 63, SPY=-1000, IEF=-1300, BIL=50),
                _phase("Tightening", 84, SPY=-400, IEF=-300, BIL=130),
                _phase("Stabilization", 105, SPY=1300, IEF=600, BIL=240),
                front_loaded=front_loaded,
            ),
            _scenario(
                "joint_decline", "Joint decline",
                "Stocks and bonds sell off together. Both recover only part of their losses.",
                _phase("Liquidation", 42, SPY=-3000, IEF=-1500, BIL=20),
                _phase("Relief rally", 42, SPY=1600, IEF=700, BIL=70),
                _phase("Slow repair", 168, SPY=800, IEF=300, BIL=250),
                front_loaded=front_loaded,
            ),
        )
