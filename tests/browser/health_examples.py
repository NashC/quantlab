"""Render both real page templates from the market tests' synthetic checkpoint."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "market"))

import health
from test_health import coverage_example


def pages(output, demo_html):
    manifest, status, now = coverage_example()
    with TemporaryDirectory(dir=output) as folder:
        root = Path(folder)
        health.select(root, demo_html)
        for prefix, source in (("", manifest), ("missing-", None)):
            health.update(root, source, status, now, "OK")
            for name in ("health.html", "dashboard.html"):
                (root / name).rename(output / (prefix + name))
