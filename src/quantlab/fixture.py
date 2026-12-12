"""Load the checked-in hand case without relying on the moving average."""

import csv
import tomllib
from datetime import date, datetime
from decimal import Decimal
from importlib.metadata import version
from io import StringIO

from quantlab.calendar import weekly_schedule, xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import (
    SCHEMA_VERSION, DataKind, DecisionSession, EvaluationSettings, SessionBar,
    SnapshotManifest, SourceRow, Stage, ValidatedDataset,
)
from quantlab.validate import validate_bar, validate_coverage


def load_fixture(files: dict[str, bytes]):
    case = tomllib.loads(files["accounting-case.toml"].decode("utf-8"))
    if case["schema_version"] != SCHEMA_VERSION or case["data_kind"] != DataKind.SYNTHETIC:
        raise ValueError("Expected the versioned synthetic accounting case")
    source = files["accounting-bars.csv"]
    snapshot_id = digest(json_bytes({name: digest(content) for name, content in files.items()}))
    rows = []
    reader = csv.DictReader(StringIO(source.decode()))
    source_id = digest(source)
    for index, row in enumerate(reader, 1):
        symbol, session, close = row["symbol"], date.fromisoformat(row["session"]), datetime.fromisoformat(row["close_utc"])
        ref = SourceRow(source_id, index)
        bar = SessionBar(
            symbol, session, close,
            *(Decimal(row[key]) for key in (
                "raw_open", "raw_high", "raw_low", "raw_close", "raw_volume_shares", "adjusted_close",
            )), ref, ref, close, close,
        )
        validate_bar(bar)
        rows.append(bar)
    first_signal = case["decisions"][0]["signal_session"]
    last_mark = case["last_mark_session"]
    calendar = xnys(first_signal, last_mark)
    for bar in rows:
        if bar.close_utc != calendar.session_close(bar.session):
            raise ValueError("Synthetic bar is timestamped outside the calendar")
    validate_coverage(tuple(rows), calendar, {"SPY": first_signal, "BIL": first_signal}, last_mark)
    schedule = weekly_schedule(calendar, first_signal, last_mark)
    if schedule != tuple(DecisionSession(
        row["signal_session"], row["cutoff_utc"], row["fill_session"],
    ) for row in case["decisions"]):
        raise ValueError("Synthetic schedule differs from the exchange calendar")
    manifest = SnapshotManifest(
        snapshot_id, SCHEMA_VERSION, DataKind.SYNTHETIC, "invented", calendar.name,
        version("exchange-calendars"), (source_id,), digest(json_bytes(rows)),
    )
    dataset = ValidatedDataset(manifest, tuple(rows))
    settings = EvaluationSettings(
        case["case"], Stage.EXPLORATORY, schedule[0].fill_session, last_mark, "SPY", "BIL", 200,
        Decimal(case["starting_cash_usd"]), Decimal(case["fee_basis_points_per_leg"]),
        Decimal("0.8"), Decimal("0.2"),
    )
    targets = {row["fill_session"]: row["target"] for row in case["decisions"]}
    return dataset, schedule, settings, targets
