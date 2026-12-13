"""Render invented, offline browser cases in a fresh temporary directory."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "src"), str(HERE), str(HERE.parent / "fixtures"), str(HERE.parent)]

from quantlab.codec import json_bytes
from quantlab.contracts import DataKind, Stage
from quantlab.dashboard import archived, payload, render, export_registry
from quantlab.dashboard.builder import render_portfolio
from quantlab.dashboard.stress import render_stress
from quantlab.dashboard.lab import render_lab
from quantlab.dashboard.demo import demo_files
from quantlab.market_study import demo as study_demo
from quantlab.records import attempt, complete, publish

from dashboard_input import accounting_view
from registry_archive import make_archive
from health_examples import pages
from test_history_dashboard import partial_dashboard
from test_readiness import partial_report
from quantlab.readiness import render as render_readiness


def pending(demo):
    """Simulate the receipt shape using demo rows, without invoking a protected evaluation."""
    identity = dict(data_kind=DataKind.MARKET, stage=Stage.FROZEN_HISTORICAL)
    metrics = dict(json.loads(demo["metrics.json"]), **identity)
    diagnostics = dict(json.loads(demo["diagnostics.json"]), **identity,
                       disposition="extend_paper", screen="extend_paper")
    files = {
        "metrics.json": json_bytes(metrics),
        "diagnostics.json": json_bytes(diagnostics),
        "ledger.csv": demo["ledger.csv"].replace(b"synthetic,exploratory,", b"market,frozen_historical,"),
        "report.md": b"Synthetic browser exercise only.",
    }
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        with attempt(home, "evaluate", **identity) as (run, started):
            complete(run, started, artifacts=publish(run, files), provenance={"commit": "synthetic"},
                     snapshot_sha256=metrics["snapshot_sha256"], disposition=diagnostics["disposition"])
        return archived(home, run.name)


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir(mode=0o700)
    (output / "stress.html").write_text(render_stress())
    (output / "lab.html").write_text(render_lab())
    (output / "portfolio.html").write_text(render_portfolio())
    (output / "study.html").write_text(study_demo())
    with TemporaryDirectory() as tmp:
        (output / "readiness.html").write_text(render_readiness(partial_report(Path(tmp))))
    with TemporaryDirectory() as tmp:
        (output / "history.html").write_text(partial_dashboard(Path(tmp)))
    demo = demo_files()
    view = payload(demo)
    html = render(view)
    # Simulate a calendar discontinuity just before the last mark. Keep
    # the archived metrics identical so this only exercises the rolling UI.
    gap = dict(view, sessionBreaks=[len(view["dates"]) - 1], partialMonths=["2008-01", "2015-12"])
    (output / "gap.html").write_text(render(gap))
    (output / "demo.html").write_text(html)
    (output / "pending.html").write_text(render(pending(demo)))
    (output / "hand.html").write_text(render(accounting_view()))
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        make_archive(home, demo)
        export_registry(home, output / "registry")
    pages(output, html)
