"""Rehearse the full Treasury study on invented prices. Optionally preflight one private input."""

import argparse
import os
import subprocess
from datetime import date
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path
from statistics import median

from quantlab import market_study, readiness, study_registration, study_workflow
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import SCHEMA_VERSION, DataKind, SessionBar, SnapshotManifest, SourceRow, ValidatedDataset
from quantlab.history_sources import _json
from quantlab.lineage import _provenance

# Flat segments deliberately repeat highs and lows. Raw prices diverge from
# adjusted prices at a synthetic share-unit change before the first recovery.
_LEVELS = {
    "2007-05-30": (100, 100, 100),
    "2007-06-28": (120, 105, 101),
    "2007-10-10": (54, 130, 102),
    "2009-03-10": (150, 120, 105),
    "2020-02-20": (112, 129, 109),
    "2020-03-24": (170, 131, 110),
    "2022-01-03": (145, 95, 111),
    "2023-01-03": (200, 141, 116),
}
_SYMBOLS = ("SPY", "IEF", "BIL")
# Independent transcription of the written mandate, in fifths.
_FIFTHS = {"candidate": (3, 1, 1), "passive": (4, 0, 1), "defensive": (3, 0, 2), "equity": (5, 0, 0)}
# Each invented shock occurs on the session after the opening mark, with a
# flat trough through window end and a rebound on the following session.
_CRISES = {
    "Financial crisis": (date(2007, 10, 9), date(2009, 3, 9)),
    "COVID-19 selloff": (date(2020, 2, 19), date(2020, 3, 23)),
    "Calendar 2022": (date(2021, 12, 31), date(2022, 12, 30)),
}


def _fixture():
    first, last = date(2007, 5, 30), date(2026, 12, 11)
    calendar = xnys(first, last)
    days = [s.date() for s in calendar.sessions_in_range(first, last)]
    if len(days) != 4917 or not set(_LEVELS).issubset({d.isoformat() for d in days}):
        raise ValueError("Recheck the Treasury v1 calendar before rehearsing")
    bars = []
    source = digest(json_bytes(dict(levels=_LEVELS, symbols=_SYMBOLS, synthetic=True)))
    for day in days:
        close = calendar.session_close(day).to_pydatetime()
        if day.isoformat() in _LEVELS:
            prices = _LEVELS[day.isoformat()]
        for symbol, price in zip(_SYMBOLS, prices, strict=True):
            ref = SourceRow(source, len(bars) + 1)
            raw = Decimal(price * (2 if symbol == "SPY" and day < date(2008, 1, 2) else 1))
            bars.append(SessionBar(symbol, day, close, raw, raw, raw, raw, Decimal(1000),
                                   Decimal(price), ref, ref, close, close))
    normalized = digest(json_bytes(bars))
    manifest = SnapshotManifest(digest(json_bytes([source, normalized])), SCHEMA_VERSION, DataKind.SYNTHETIC,
                                "Invented levels", "XNYS", version("exchange-calendars"), (source,), normalized)
    return ValidatedDataset(manifest, tuple(bars)), days


def _near(actual, expected):
    if isinstance(expected, Fraction):
        expected = Decimal(expected.numerator) / expected.denominator
    if (not isinstance(actual, (str, Decimal)) or not Decimal(actual).is_finite()
            or abs(Decimal(actual) - expected) > Decimal("1e-43") * max(1, abs(expected))):
        raise ValueError("Synthetic study differs from independent calculation")


def _rolling(days, path, baseline, stats):
    """Compare each complete year of returns with the same 252 intervals of 80/20."""
    windows = list(zip(days, days[252:]))
    gains = [Fraction(path[end], path[start]) - 1 for start, end in windows]
    excess = [gain + 1 - Fraction(baseline[end], baseline[start])
              for gain, (start, end) in zip(gains, windows, strict=True)]
    wins, ties = sum(x > 0 for x in excess), excess.count(0)
    if (stats["windows"], stats["wins"], stats["ties"], stats["losses"]) != (
            len(windows), wins, ties, len(windows) - wins - ties):
        raise ValueError("Unexpected rolling comparison counts")
    _near(stats["win_rate"], Fraction(wins, len(windows)))
    for values, prefix in ((gains, ""), (excess, "excess_")):
        worst = values.index(min(values))
        if (stats[f"worst_{prefix}start"], stats[f"worst_{prefix}end"]) != windows[worst]:
            raise ValueError("Incorrect rolling comparison dates")
        _near(stats[f"worst_{prefix}return"], values[worst])
        _near(stats[f"median_{prefix}return"], median(values))
    return len(windows)


def _crises(days, replay):
    """Check attribution from the invented price jumps and original holdings in fifths."""
    checked = 0
    if set(replay) != {"Synthetic · " + label for label in _CRISES}:
        raise ValueError("Expected all three synthetic crisis windows")
    for label, (start, end) in _CRISES.items():
        window = replay["Synthetic · " + label]
        first, last = days.index(start), days.index(end)
        trough, recovery = days[first + 1], days[last + 1]
        if ((window["start"], window["end"], window["cutoff"], window["intervals"])
                != (start, end, days[-1], last - first) or window["portfolios"].keys() != _FIFTHS.keys()):
            raise ValueError("Incorrect synthetic crisis period or portfolios")
        before = _LEVELS[max(d for d in _LEVELS if d <= start.isoformat())]
        after = _LEVELS[trough.isoformat()]
        for arm, weights in _FIFTHS.items():
            item = window["portfolios"][arm]
            initial = sum(n * p for n, p in zip(weights, before, strict=True))
            pieces = {s: Fraction(n * (b - a), initial) for s, n, a, b in
                      zip(_SYMBOLS, weights, before, after, strict=True) if n}
            loss = -sum(pieces.values())
            _near(item["gain"], -loss)
            detail = item["drawdown"]
            if (not detail or (detail["peak"], detail["trough"], detail["recovery"]) != (start, trough, recovery)
                    or detail["sessions_from_trough"] != last - first
                    or detail["days_from_trough"] != (recovery - trough).days):
                raise ValueError("Incorrect synthetic crisis recovery")
            _near(detail["loss"], loss)
            for values in (item["contributions"], detail["contributions"]):
                if values.keys() != pieces.keys():
                    raise ValueError("Incorrect synthetic crisis sleeves")
                for symbol, amount in pieces.items():
                    _near(values[symbol], amount)
            checked += 1
    return checked


def _reference(days, fee, arm, summary, diagnostics, ledger):
    """Work directly in fifths and dollar levels, without using production asset units."""
    parts = _FIFTHS[arm]

    def amounts(levels):
        return [weight * price for weight, price in zip(parts, levels, strict=True)]

    totals = {day: sum(amounts(prices)) for day, prices in _LEVELS.items()}
    path = {}
    level = totals["2007-05-30"]
    for day, row in zip(days, _json(ledger), strict=True):
        level = totals.get(day.isoformat(), level)
        path[day] = level
        # 500 level units at entry. The fee applies to invested dollars.
        balance = Fraction(10000 * 10000 * level, (10000 + fee) * 500)
        _near(row["wealth_after_fees_usd"], balance)

    terminal = amounts(_LEVELS["2023-01-03"])
    weights = {s: Fraction(n, sum(terminal)) for s, n in zip(_SYMBOLS, terminal, strict=True) if n}
    if weights.keys() != summary["closing_weights"].keys():
        raise ValueError("Unexpected closing sleeves")
    for symbol, expected in weights.items():
        _near(summary["closing_weights"][symbol], expected)
    _near(summary["ending_wealth_usd"], balance)
    _near(summary["fees_usd"], Fraction(10000 * fee, 10000 + fee))
    _near(summary["turnover"], Fraction(10000, 10000 + fee))
    growth = (Decimal(balance.numerator) / balance.denominator / 10000) ** (
        Decimal("365.25") / (days[-1] - days[0]).days) - 1
    _near(summary["cagr"], growth)
    # The first shock is the deepest in every arm. Equal highs and lows must
    # select the latest peak, first trough and first recovery at both costs.
    peak, trough, recovery = date(2007, 10, 9), date(2007, 10, 10), date(2009, 3, 10)
    detail = diagnostics["drawdowns"][arm]
    if (not detail or (detail["peak"], detail["trough"], detail["recovery"]) != (peak, trough, recovery)
            or detail["days_from_trough"] != (recovery - trough).days):
        raise ValueError("Synthetic peak, trough or recovery is incorrect")
    loss = Fraction(path[peak] - path[trough], path[peak])
    _near(summary["max_drawdown"], loss)
    _near(detail["loss"], loss)
    windows = {"SPY peak to trough": (peak, trough), **_CRISES}
    for label, (start, end) in windows.items():
        _near(diagnostics["stress"][label][arm], Fraction(path[end] - path[start], path[start]))
    return loss, growth, path


def rehearse():
    """No input argument can select private prices or cause a publication."""
    rules = study_registration.protocol()
    protocol_id = digest(json_bytes(rules))
    dataset, days = _fixture()
    if dataset.manifest.data_kind is not DataKind.SYNTHETIC:
        raise ValueError("Rehearsal requires synthetic inputs")
    files, results, outcome = market_study._comparison(dataset, dict(rules, registration_sha256=protocol_id), {})
    html = files["dashboard"]
    if b"Invented prices" not in html or b"Synthetic example" not in html:
        raise ValueError("Missing synthetic dashboard labels")
    receipt = dict(protocol_sha256=protocol_id, results=results, decision=outcome, dashboard_sha256=digest(html))
    checked = study_workflow.cross_check(receipt, files)
    with localcontext(Context(prec=85)):
        measured = {}
        rolling = crises = 0
        for fee in (5, 15):
            group = results[str(fee)]
            crises += _crises(days, group["crisis_replay"])
            for arm in _FIFTHS:
                measured[fee, arm] = _reference(days, fee, arm, group["portfolios"][arm],
                                                group["diagnostics"], files[f"{fee}/{arm}"])
            for arm in _FIFTHS:
                stats = group["robustness"]["portfolios"][arm]["rolling"]["252"]
                rolling += _rolling(days, measured[fee, arm][2], measured[fee, "passive"][2], stats)
        base, candidate = measured[5, "passive"], measured[5, "candidate"]
        relief, cost = base[0] - candidate[0], base[1] - candidate[1]
        _near(outcome["drawdown_relief"], relief)
        _near(outcome["growth_cost"], cost)
        expected = "worth_observation" if relief >= Fraction(1, 20) and cost <= Decimal("0.01") else "keep_passive"
        if checked["decision"] != expected:
            raise ValueError("Synthetic decision disagrees with the written thresholds")
    return dict(status="PASS", data_kind="synthetic", protocol_sha256=protocol_id,
                snapshot_sha256=dataset.manifest.snapshot_sha256, comparison_sha256=digest(json_bytes(receipt)),
                ledgers=checked["ledgers"], closes_verified=len(days) * checked["ledgers"],
                common_window_returns_verified=checked["ledgers"] * (1 + len(_CRISES)),
                crisis_attributions_verified=crises, rolling_windows_verified=rolling, example_decision=outcome)


def report(home, *, rehearsal_only=False, **selection):
    if rehearsal_only and any(v is not None for v in selection.values()):
        raise ValueError("Do not select private inputs for a synthetic-only rehearsal")
    revision = None if rehearsal_only else _provenance()
    result = dict(schema=1, purpose="treasury_readiness", research_authorized=False,
                  historical_decision=None, rehearsal=rehearse())
    if rehearsal_only:
        return dict(result, status="SYNTHETIC_ONLY")
    study = readiness.assess_treasury(home, **selection)
    if _provenance() != revision:
        raise ValueError("Checkout or environment changed during preflight")
    if digest(json_bytes(study_registration.protocol())) != result["rehearsal"]["protocol_sha256"]:
        raise ValueError("Protocol changed during preflight")
    stage = "BLOCKED"
    action = study["action"]
    if study["status"] == "Ready":
        if revision["dirty"]:
            action = "Use a clean revision and repeat readiness before execution."
        else:
            stage = "READY_FOR_OWNER_REVIEW"
    elif study["checks"]["approval"] == "Verified":
        stage = "AWAITING_REGISTRATION"
    elif study["checks"]["qualification"] == "Passed":
        stage = "AWAITING_APPROVAL"
    return dict(result, status=stage, preflight=study, next_step=action,
                checkout={k: revision[k] for k in ("commit", "dirty", "code_sha256", "lock_sha256")})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--rehearsal-only", action="store_true")
    for name in ("snapshot", "release", "registration"):
        mode.add_argument("--" + name)
    parser.add_argument("--events", type=Path)
    args = vars(parser.parse_args(argv))
    if args["rehearsal_only"] == bool(args["events"]):
        parser.error("Use --events only with a selected private snapshot, release or registration")
    try:
        result = report(Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")), **args)
    except (OSError, ArithmeticError, ValueError, TypeError, KeyError, IndexError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Treasury readiness failed · {exc}\n")
    print(json_bytes(result).decode(), end="")
    if result["status"] not in ("SYNTHETIC_ONLY", "READY_FOR_OWNER_REVIEW"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
