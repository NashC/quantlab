"""Exercise paired decision sensitivity on invented prices only."""

from datetime import date
from decimal import Context, Decimal, localcontext
from importlib.metadata import version
from itertools import product

from quantlab import market_study, study_dashboard, study_registration
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import SCHEMA_VERSION, DataKind, SessionBar, SnapshotManifest, SourceRow, ValidatedDataset

# Straddle both thresholds. One shared holding moves at the trough and the
# candidate-only holding moves at exit. There are four feasible paired paths.
_DATES = ("2024-01-02", "2024-01-03", "2024-01-04")
_CHOICES = {(_DATES[1], "SPY"): ("74", "76"), (_DATES[2], "IEF"): ("100", "99.90")}


def _fixture(choices):
    days = list(map(date.fromisoformat, _DATES))
    calendar = xnys(days[0], days[-1])
    rows = [(day, symbol, Decimal(choices.get((day.isoformat(), symbol), "100")))
            for day in days for symbol in study_registration.SYMBOLS]
    source = digest(json_bytes(rows))
    bars = []
    for index, (day, symbol, price) in enumerate(rows, 1):
        close = calendar.session_close(day).to_pydatetime()
        ref = SourceRow(source, index)
        bars.append(SessionBar(symbol, day, close, price, price, price, price, Decimal(1000),
                               price, ref, ref, close, close))
    key = digest(json_bytes(bars))
    manifest = SnapshotManifest(key, SCHEMA_VERSION, DataKind.SYNTHETIC, "Invented paired shocks",
                                "XNYS", version("exchange-calendars"), (source,), key)
    return ValidatedDataset(manifest, tuple(bars))


def _range(rows, rules):
    relief = [r["drawdown_relief"] for r in rows]
    cost = [r["growth_cost"] for r in rows]
    if not rows or not all(v.is_finite() for v in relief + cost):
        raise ValueError("Expected finite paired comparisons")
    need, limit = Decimal(rules["min_drawdown_relief"]), Decimal(rules["max_growth_cost"])
    if min(relief) >= need and max(cost) <= limit:
        result = "ALL_MEET"
    elif max(relief) < need or min(cost) > limit:
        result = "ALL_MISS"
    else:
        # Different paths can supply the two extrema. Do not infer a reversal.
        result = "INCONCLUSIVE"
    return dict(drawdown_relief=[min(relief), max(relief)], growth_cost=[min(cost), max(cost)],
                conservative_screen=result)


def rehearse():
    """Keep both arms on the same quote at every date, including entry/exit."""
    rules = dict(study_registration.protocol(), first_session=_DATES[0], last_session=_DATES[-1])
    primary, context = rules["primary_fee_bp"], rules["sensitivity_fee_bp"]
    outcomes = {}
    other = []
    for bits in product((0, 1), repeat=len(_CHOICES)):
        choices = {key: values[b] for (key, values), b in zip(_CHOICES.items(), bits, strict=True)}
        prices = _fixture(choices)
        if prices.manifest.data_kind is not DataKind.SYNTHETIC:
            raise ValueError("Sensitivity rehearsal requires synthetic prices")
        scenarios = market_study._scenarios(prices, rules)
        outcomes[bits] = study_dashboard.decision(rules, scenarios)
        # Context only. Never let the second fee determine a decision.
        base, candidate = (scenarios[context][k] for k in ("passive", "candidate"))
        with localcontext(Context(prec=110)):
            other.append(dict(drawdown_relief=base.max_drawdown - candidate.max_drawdown,
                              growth_cost=base.cagr - candidate.cagr))

    influence = []
    for i, (day, symbol) in enumerate(_CHOICES):
        pairs = [(row, outcomes[bits[:i] + (1,) + bits[i + 1:]]) for bits, row in outcomes.items() if not bits[i]]
        influence.append(dict(symbol=symbol, date=day, comparisons=len(pairs),
                              decision_changes=sum(a["status"] != b["status"] for a, b in pairs)))
    sensitivity = _range(other, rules)
    del sensitivity["conservative_screen"]
    return dict(data_kind="synthetic", paired_paths=len(outcomes), primary_fee_bp=primary,
                sensitivity_fee_bp=context, primary=_range(list(outcomes.values()), rules),
                context=sensitivity, influential_observations=influence,
                observed_outcomes=sorted({v["status"] for v in outcomes.values()}),
                historical_decision=None, research_authorized=False)


if __name__ == "__main__":
    print(json_bytes(rehearse()).decode(), end="")
