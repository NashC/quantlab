"""A reproducible invented path for exercising the UI with the real evaluator."""

from decimal import Decimal
from importlib.metadata import version
from math import exp, log
from random import Random

from quantlab.calendar import weekly_schedule, xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import (
    SCHEMA_VERSION, DataKind, SessionBar, SnapshotManifest, SourceRow, Stage, ValidatedDataset,
)
from quantlab.diagnostics import diagnose
from quantlab.evaluate import evaluate
from quantlab.ingest import FIRST_SIGNAL, LAST_MARK, STARTS
from quantlab.lineage import ROOT
from quantlab.report import outputs
from quantlab.spec import load_evaluation_settings


def demo_files() -> dict[str, bytes]:
    settings = load_evaluation_settings(ROOT / "specs/trend-v1.toml", Stage.EXPLORATORY)
    start = min(STARTS.values())
    calendar = xnys(start, LAST_MARK)
    schedule = weekly_schedule(calendar, FIRST_SIGNAL, LAST_MARK)
    sessions = calendar.sessions_in_range(start, LAST_MARK)
    rng = Random(731)
    # Join arbitrary price levels with noisy log-price bridges, including
    # gradual declines, abrupt reversals and a range-bound period.
    levels = [82, 93, 100, 115, 108, 127, 103, 90, 116, 133, 149, 142,
              158, 181, 156, 136, 167, 181, 204, 197, 219, 239, 216, 248, 269, 264, 291, 308]
    prices = []
    for i, (left, right) in enumerate(zip(levels, levels[1:])):
        count = len(sessions) * (i + 1) // (len(levels) - 1) - len(prices)
        walk = [0.]
        for _ in range(count):
            walk.append(walk[-1] + rng.gauss(0, .009))
        for j in range(1, count + 1):
            prices.append(left * exp(walk[j] + (log(right / left) - walk[-1]) * j / count))

    source = digest(json_bytes(prices))
    bars = []
    for i, (session, price) in enumerate(zip(sessions, prices, strict=True)):
        close = calendar.session_close(session).to_pydatetime()
        for symbol, level in (("SPY", price), ("BIL", 90 * exp(i * .00008 + rng.gauss(0, .0003)))):
            value = Decimal(f"{level:.5f}")
            ref = SourceRow(source, len(bars) + 1)
            bars.append(SessionBar(symbol, session.date(), close, value, value, value, value,
                                   Decimal(1000000), value, ref, ref, close, close))
    identity = digest(json_bytes(bars))
    manifest = SnapshotManifest(identity, SCHEMA_VERSION, DataKind.SYNTHETIC, "invented", calendar.name,
                                version("exchange-calendars"), (source,), identity)
    dataset = ValidatedDataset(manifest, tuple(bars))
    result = evaluate(dataset, schedule, settings)
    artifacts = outputs(result, dataset, schedule, settings, None)
    artifacts["diagnostics.json"] = json_bytes(diagnose(result, dataset, schedule, settings))
    return artifacts
