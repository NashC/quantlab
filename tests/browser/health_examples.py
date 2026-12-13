"""Render both real page templates from the market tests' synthetic checkpoint."""
import sys
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "market"))

import health
from test_health import coverage_example, reference_example


def pages(output, demo_html):
    manifest, status, now = coverage_example()
    with TemporaryDirectory(dir=output) as folder:
        root = Path(folder)
        health.select(root, demo_html)
        # On Tuesday the last export predates the 18:35 deadline. Monday's
        # bars remain visible but the file cannot establish a missed capture.
        _, earlier, _ = coverage_example()
        tomorrow = now + timedelta(days=1)
        stamp = (tomorrow - timedelta(minutes=70)).isoformat()
        earlier["collector"].update(export_at=stamp, checked=stamp)
        earlier["research"]["checked"] = stamp
        for prefix, source, check, clock in (
            ("", manifest, status, now),
            ("missing-", None, status, now),
            ("stale-", manifest, earlier, tomorrow),
        ):
            reference_example(check, now)
            if prefix == "missing-":
                check["research"]["references"]["series"]["curve"].update(
                    state="Review", flags=["Backfilled"], inserted=1, first_revision="2026-12-07")
            health.update(root, source, check, clock, "OK")
            for name in ("health.html", "dashboard.html"):
                (root / name).rename(output / (prefix + name))
