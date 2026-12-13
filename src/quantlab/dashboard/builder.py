"""Offline allocation sandbox. This page has no archive or market input."""

from datetime import date
from decimal import Decimal
from importlib.metadata import version
from math import exp
from pathlib import Path
from random import Random

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import (
    SCHEMA_VERSION, DataKind, SessionBar, SnapshotManifest, SourceRow, ValidatedDataset,
)
from quantlab.diversification import analyze_diversification


# Invented factor loadings on two shared shocks and an independent shock.
# Symbols are labels for editing exercises. No parameters are fitted to ETFs.
SYNTHETIC_SEED = 4571
LOADINGS = {
    "BIL": (0, 0, .03), "EEM": (.90, .05, .76), "EFA": (.79, .09, .51),
    "GLD": (-.11, .33, .81), "IEF": (-.09, .55, .16), "IWM": (1.1, 0, .53),
    "QQQ": (1.2, -.23, .43), "SPY": (1, 0, .22), "TLT": (-.17, 1.1, .36),
    "VNQ": (.69, .44, .50),
}


def synthetic_dataset() -> ValidatedDataset:
    """Build a repeatable three-year scenario with a selloff and recovery."""
    start, end = date(2022, 1, 3), date(2024, 12, 31)
    calendar = xnys(start, end)
    rng = Random(SYNTHETIC_SEED)
    levels = dict.fromkeys(LOADINGS, 100.0)
    rows = []
    for i, session in enumerate(calendar.sessions_in_range(start, end)):
        close = calendar.session_close(session).to_pydatetime()
        shock = -.005 if 185 <= i < 230 else .003 if 230 <= i < 295 else 0
        common = rng.gauss(.0003 + shock, .009)
        other = rng.gauss(.00004, .006)
        for symbol, (a, b, noise) in LOADINGS.items():
            if i:
                levels[symbol] *= exp(.00006 + a * common + b * other + noise * rng.gauss(0, .01))
            rows.append((symbol, session.date(), close, Decimal(f"{levels[symbol]:.6f}")))

    source = digest(json_bytes(rows))
    bars = []
    for index, (symbol, day, close, price) in enumerate(rows, 1):
        ref = SourceRow(source, index)
        bars.append(SessionBar(symbol, day, close, price, price, price, price,
                               Decimal(1000000), price, ref, ref, close, close))
    identity = digest(json_bytes(bars))
    manifest = SnapshotManifest(identity, SCHEMA_VERSION, DataKind.SYNTHETIC, "invented",
                                calendar.name, version("exchange-calendars"), (source,), identity)
    return ValidatedDataset(manifest, tuple(bars))


def portfolio_data() -> dict:
    dataset = synthetic_dataset()
    # Covariance and correlation do not depend on the weights. Send these
    # once, leaving only the two mixes' risk calculations to the browser.
    weights = dict.fromkeys(LOADINGS, Decimal(".1"))
    report = analyze_diversification(dataset, weights, benchmark="SPY", window=63)
    prices = {(bar.session, bar.symbol): float(bar.adjusted_close) for bar in dataset.bars}
    samples = dict(full=report.full, stress=report.stress, ordinary=report.ordinary,
                   trailing=report.rolling[-1].risk)
    return {
        "snapshot_sha256": report.snapshot_sha256,
        "symbols": list(report.symbols),
        "dates": [day.isoformat() for day in report.sessions],
        "prices": [[prices[day, symbol] for symbol in report.symbols] for day in report.sessions],
        "samples": {key: dict(observations=s.observations, covariance=s.covariance,
                              correlation=s.correlation, asset_volatility=s.asset_volatility)
                    for key, s in samples.items()},
    }


def render_portfolio() -> str:
    assets = Path(__file__).parent

    def bundle(*names):
        return "\n".join((assets / name).read_text(encoding="utf-8") for name in names)

    data = json_bytes(portfolio_data()).decode().replace("<", r"\u003c")
    css = bundle("style.css", "portfolio.css", "comparison.css", "allocation-risk.css")
    js = bundle("comparison.js", "allocation-risk.js", "portfolio.js", "builder.js")
    return (bundle("portfolio.html").replace("/*STYLE*/", css)
            .replace("/*APP*/", js).replace("/*DATA*/", data))
