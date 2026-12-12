"""Produce the dashboard's actual accounting view using only invented input files."""

import json
from datetime import UTC, datetime
from pathlib import Path

from quantlab.cli import FIXTURES, _calculate
from quantlab.dashboard import payload


def accounting_view() -> dict:
    inputs = {name: Path(__file__).with_name(name).read_bytes() for name in FIXTURES}
    recorded = datetime(2026, 12, 23, tzinfo=UTC)
    run = "synthetic-accounting"
    _, _, files = _calculate("fixture", inputs, recorded, run)
    return dict(payload(files), run=run, recorded=recorded.isoformat(), commit="test",
                replay=None, report=files["report.md"].decode())


if __name__ == "__main__":
    print(json.dumps(accounting_view(), allow_nan=False))
