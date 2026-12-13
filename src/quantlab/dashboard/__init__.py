"""Read-only, self-contained views of historical output artifacts."""

import csv
import json
import os
from calendar import monthrange
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory, mkstemp

from quantlab.calendar import xnys
from quantlab.codec import json_bytes
from quantlab.contracts import DataKind, Portfolio, Stage
from quantlab.diagnostics import LIMIT, drawdown_detail, episodes, stress_passes
from quantlab.lineage import ROOT, _completed_receipt, _verified_files, matching_replay
from quantlab.records import run_path
from quantlab.registry import history, review
from quantlab.dashboard.catalog import catalog

ASSETS = Path(__file__).parent


def archived(home: Path, run_id: str, *, registry=False) -> dict:
    run = run_path(home, run_id)
    receipt = _completed_receipt(run)
    expected = {
        "develop": (DataKind.MARKET, Stage.EXPLORATORY),
        "evaluate": (DataKind.MARKET, Stage.FROZEN_HISTORICAL),
        "fixture": (DataKind.SYNTHETIC, Stage.EXPLORATORY),
    }
    if expected.get(receipt["operation"]) != (receipt["data_kind"], receipt["stage"]):
        raise ValueError("Choose a completed development, evaluation or fixture run")
    try:
        replay = matching_replay(home, receipt)
    except ValueError as exc:
        if "Complete a matching replay" not in str(exc):
            raise
        replay = None
    if registry and receipt["operation"] == "evaluate" and not replay:
        raise ValueError("Frozen replay changed during registry generation")
    files = _verified_files(run, receipt)
    view = payload(files)
    if any(view["metrics"][key] != receipt[key] for key in ("stage", "data_kind", "snapshot_sha256")):
        raise ValueError("Metrics do not match the run receipt")
    # Read only the provider label from the verified snapshot. Never embed raw
    # exports, owner metadata or the rest of the input manifest in the page.
    if "snapshot.json" in files:
        snapshot = json.loads(files["snapshot.json"])
        manifest = snapshot.get("manifest", {}) if isinstance(snapshot, dict) else None
        if not isinstance(manifest, dict):
            raise ValueError("Invalid archived snapshot manifest")
        if manifest and (manifest.get("snapshot_sha256") != receipt["snapshot_sha256"]
                         or manifest.get("data_kind") != receipt["data_kind"]
                         or snapshot.get("stage") != receipt["stage"]):
            raise ValueError("Snapshot does not match the run receipt")
        provider = manifest.get("provider")
        if isinstance(provider, str) and provider.strip():
            view["provider"] = provider.strip()
    if receipt["operation"] == "evaluate" and (
        not view["diagnostics"] or view["diagnostics"]["disposition"] != receipt["disposition"]
        or view["diagnostics"]["screen"] != receipt["disposition"]
    ):
        raise ValueError("Frozen disposition differs from the receipt")
    if registry or receipt["operation"] == "evaluate":
        decision = review(home, receipt, files, replay)
        if decision:
            view["ownerDecision"] = decision
    return dict(view, run=run_id, recorded=receipt["recorded_at_utc"], commit=receipt["provenance"]["commit"],
                replay=replay and replay["run_id"], report=files["report.md"].decode())


def stress_results(info: dict) -> dict[str, bool | None]:
    results = {}
    for name in ("180", "220", "fee", "delay"):
        variant = info["stresses"].get(name)
        if variant is None:
            results[name] = None
            continue
        spy = variant["comparison"][Portfolio.BUY_HOLD_SPY]
        results[name] = stress_passes(name, Decimal(spy["relief"]), Decimal(spy["cost"]))
    return results


def check_rows(info: dict, stresses: dict, warnings: list) -> list:
    """Display selected criteria at original precision. The saved screen remains authoritative."""
    spy = info["base"][Portfolio.BUY_HOLD_SPY]
    mix = info["base"][Portfolio.BUY_HOLD_80_20]
    recovered = sum(event["recovery"] is not None for event in info["episodes"])
    warning_count = len(warnings) + sum(len(v["warnings"]) for v in info["stresses"].values())
    passed = sum(result is True for result in stresses.values())
    protected = sum(Decimal(event["relief"]) > 0 for event in info["episodes"])
    return [
        ("Relief vs SPY", "At least 5 pp vs SPY", Decimal(spy["relief"]) >= Decimal(".05"),
         f'{Decimal(spy["relief"]) * 100:+.2f} pp'),
        ("Growth cost vs SPY", "At most 2 pp vs SPY", Decimal(spy["cost"]) <= LIMIT,
         f'{Decimal(spy["cost"]) * 100:+.2f} pp'),
        ("Passive mix", "Less drawdown and at least as much growth as the 80/20 mix",
         Decimal(mix["relief"]) > 0 and Decimal(mix["cost"]) <= 0, None),
        ("Protected declines", "Positive relief in at least two SPY declines of 10% or more",
         protected >= 2, f'{protected} of {len(info["episodes"])}'),
        ("Exit cycles", "At least two completed SPY to BIL to SPY cycles", info["cycles"] >= 2, info["cycles"]),
        ("Recoveries", "At least one qualifying decline must recover to the SPY peak",
         recovered > 0, f'{recovered} of {len(info["episodes"])}'),
        ("Stress tests", "All four variants must reduce drawdown vs SPY. Higher fees and later fills must also "
         "keep annual growth cost at or below 2 pp", passed == len(stresses), f'{passed} of {len(stresses)}'),
        ("Liquidity warnings", "No unresolved warnings on the base or any stress path",
         warning_count == 0, warning_count),
        ("Best year removed", f'Positive cumulative log excess vs the mix after removing {info["removed_year"]}',
         Decimal(info["remaining_log_excess"]) > 0, f'{Decimal(info["remaining_log_excess"]) * 100:+.2f} log pts'),
    ]


def _validate_episodes(events: list, sessions: list[str]) -> None:
    """Reject unknown dates before the chart can mistake a missing index for pre-entry cash."""
    indices = {day: i for i, day in enumerate(sessions)}
    previous = -1
    for event in events:
        peak = -1 if event["peak"] == "initial_cash" else indices.get(event["peak"], -2)
        trough = indices.get(event["trough"], -2)
        recovered = event["recovery"] is not None
        end = indices.get(event["recovery"], -2) if recovered else len(sessions)
        if not previous <= peak < trough < end:
            raise ValueError("Drawdown episode does not match the ledger sessions")
        previous = end


def _validate_attribution(info, paths, marks):
    """Reconcile saved log contributions before rounding to JavaScript numbers."""
    trend, spy, mix = (paths[p] for p in Portfolio)
    tolerance = Decimal("1e-35")

    def amount(value):
        try:
            if isinstance(value, str) and (number := Decimal(value)).is_finite():
                return number
        except InvalidOperation:
            pass
        raise ValueError("Expected a finite archived attribution amount")

    with localcontext(prec=50):
        terms = info.get("attribution")
        if terms is not None:
            if not isinstance(terms, dict):
                raise ValueError("Invalid saved attribution")
            saved = amount(terms.get("relative_log_growth"))
            total = sum(amount(terms.get(k)) for k in ("less_equity", "timing", "trading_costs"))
            if abs(total - saved) > tolerance or abs((trend[-1] / spy[-1]).ln() - saved) > tolerance:
                raise ValueError("Saved SPY attribution does not reconcile with ending wealth")

        # Each year's log returns telescope to its change in relative wealth.
        # Check each year, not just the sum, since removing one affects the screen.
        annual = {k: amount(v) for k, v in info["annual_log_excess_vs_mix"].items()}
        ends = {str(day.year): i for i, day in enumerate(marks, 1)}
        if annual.keys() != ends.keys():
            raise ValueError("Annual mix contributions do not cover the scoring years")
        start = 0
        for year, end in ends.items():
            expected = ((trend[end] / trend[start]) / (mix[end] / mix[start])).ln()
            if abs(expected - annual[year]) > tolerance:
                raise ValueError("Annual mix contribution does not reconcile with the ledger")
            start = end
        strongest = max(ends, key=annual.get)
        remaining = sum(v for k, v in annual.items() if k != strongest)
        if str(info["removed_year"]) != strongest or abs(remaining - amount(info["remaining_log_excess"])) > tolerance:
            raise ValueError("Saved strongest-year exclusion does not reconcile")


def _calendar_coverage(sessions: list[str]) -> dict:
    """Compare the entire saved month with XNYS, including holidays and both edges."""
    first = date.fromisoformat(sessions[0]).replace(day=1)
    final = date.fromisoformat(sessions[-1])
    last = final.replace(day=monthrange(final.year, final.month)[1])
    calendar = xnys(first, last).sessions_in_range(first, last)
    expected = {s.date().isoformat(): i for i, s in enumerate(calendar)}
    partial = sorted({s[:7] for s in set(expected).symmetric_difference(sessions)})
    # Mark the first saved close following each broken interval. A window
    # starting on that close can still use all subsequent intact returns.
    breaks = [i for i, (a, b) in enumerate(zip(sessions, sessions[1:]), 1)
              if a not in expected or b not in expected or expected[b] != expected[a] + 1]
    return dict(partialMonths=partial, **({"sessionBreaks": breaks} if breaks else {}))


def _drawdown_source(path, days, recorded=...):
    """Select ledger rows before converting to chart floats. Index -1 denotes pre-fee cash."""
    with localcontext(prec=50):
        detail = drawdown_detail(days, path)
    if recorded is not ... and json_bytes(detail) != json_bytes(recorded):
        raise ValueError("Saved drawdown does not match the ledger")
    if not detail:
        return None
    source = {}
    for key in ("peak", "trough", "recovery"):
        day = detail[key]
        i = days.index(day) if day is not None else None
        source[key] = i - 1 if i is not None else None
        source[key + "USD"] = str(path[i]) if i is not None else None
    return source


def payload(files: dict[str, bytes]) -> dict:
    metrics = json.loads(files["metrics.json"])
    info = json.loads(files.get("diagnostics.json", b"null"))
    days = {p: [] for p in Portfolio}
    wealth = {p: [] for p in Portfolio}
    losses = {p: [] for p in Portfolio}
    starting_cash = Decimal(metrics["starting_cash_usd"])
    peaks = {p: starting_cash for p in Portfolio}
    held, decisions = [], []
    for row in csv.DictReader(StringIO(files["ledger.csv"].decode())):
        if any(row[key] != metrics[key] or (info and info[key] != metrics[key])
               for key in ("data_kind", "stage", "snapshot_sha256")):
            raise ValueError("Inconsistent dashboard artifact identities")
        p = Portfolio(row["portfolio"])
        days[p].append(row["session"])
        value = Decimal(row["wealth_after_fees_usd"])
        if not value.is_finite() or value <= 0:
            raise ValueError("Expected positive finite ledger wealth")
        peaks[p] = max(peaks[p], value)
        with localcontext(prec=50):
            drawdown = 1 - value / peaks[p]
            if drawdown != Decimal(row["drawdown"]):
                raise ValueError("Ledger drawdown does not match net wealth")
        wealth[p].append(value)
        losses[p].append(drawdown)
        if p == Portfolio.TREND:
            weights = (Decimal(row["spy_weight_after_close"]), Decimal(row["bil_weight_after_close"]))
            position = {(1, 0): "SPY", (0, 1): "BIL"}.get(weights)
            previous = held[-1] if held else "Cash"
            if not position or position != (row["target"] or previous):
                raise ValueError("Trend holdings do not match the recorded targets")
            held.append(position)
            if row["target"]:
                decisions.append({key: row[key] for key in (
                    "session", "signal_session", "modeled_cutoff_utc", "target", "signal_adjusted_close",
                    "trailing_mean", "spy_raw_fill", "bil_raw_fill", "traded_usd", "fees_usd", "wealth_after_fees_usd",
                )} | {"previous": previous})
    sessions = days[Portfolio.TREND]
    if (not decisions or len(sessions) < 2 or any(days[p] != sessions for p in Portfolio) or sessions != sorted(set(sessions))
            or (sessions[0], sessions[-1]) != (metrics["first_fill_session"], metrics["last_mark_session"])
            or [row["portfolio"] for row in metrics["portfolios"]] != list(Portfolio)):
        raise ValueError("Expected three aligned portfolios over the scoring window")
    marks = [date.fromisoformat(s) for s in sessions]
    elapsed = (marks[-1] - marks[0]).days
    paths = {p: [starting_cash, *wealth[p]] for p in Portfolio}
    days_with_cash = ["initial_cash", *marks]
    sources = []
    for summary in metrics["portfolios"]:
        p = Portfolio(summary["portfolio"])
        if (wealth[p][-1] != Decimal(summary["ending_wealth_usd"])
                or max(losses[p]) != Decimal(summary["max_drawdown"])):
            raise ValueError("Portfolio metrics do not match the ledger")

        with localcontext(prec=50):
            annual = (wealth[p][-1] / starting_cash) ** (Decimal("365.25") / elapsed) - 1
        if summary["cagr"] is None or Decimal(summary["cagr"]) != annual:
            raise ValueError("Saved CAGR does not match the scoring period and ledger")
        recorded = (info or {}).get("drawdowns", {}).get(p, ...)
        sources.append(_drawdown_source(paths[p], days_with_cash, recorded))

    checks, stresses = [], {}
    if info:
        _validate_episodes(info["episodes"], sessions)
        _validate_attribution(info, paths, marks)
        # Use the original precision until the saved episode dates and values reconcile.
        with localcontext(prec=50):
            expected = episodes(["initial_cash", *sessions], paths)
        if json_bytes(expected) != json_bytes(info["episodes"]):
            raise ValueError("Saved SPY declines do not match the ledger")
        if info["cycles"] != metrics["trend_exit_cycles"]["completed_count"]:
            raise ValueError("Exit cycle counts disagree")
        for row in metrics["trend_vs_controls"]:
            comparison = info["base"][row["control"]]
            if (Decimal(row["max_drawdown_relief"]) != Decimal(comparison["relief"])
                    or Decimal(row["cagr_cost"]) != Decimal(comparison["cost"])):
                raise ValueError("Diagnostic comparisons do not match portfolio metrics")
        stresses = stress_results(info)
        checks = check_rows(info, stresses, metrics["warnings"])
    return dict(metrics=metrics, diagnostics=info, checks=checks, stresses=stresses,
                dates=sessions, wealth=[[float(x) for x in path] for path in wealth.values()],
                losses=[[-float(x) for x in path] for path in losses.values()],
                drawdownSources=sources, **_calendar_coverage(sessions),
                held=held, decisions=decisions)


def render(view: dict) -> str:
    template = (ASSETS / "index.html").read_text()
    data = json.dumps(view, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")

    def bundle(*names):
        return "\n".join((ASSETS / name).read_text() for name in names)

    styles = bundle("style.css", "metrics.css", "waterfall.css", "heatmap.css")
    scripts = bundle("rolling.js", "risk.js", "interaction.js", "heatmap.js", "timeline.js",
                     "drawdowns.js", "metrics.js", "waterfall.js", "app.js")
    return template.replace("/*STYLE*/", styles).replace("/*APP*/", scripts).replace("/*DATA*/", data)


def _private_page(path: Path, page: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        output.write(page)


def render_registry(home: Path, *, pages: Path | None = None) -> str:
    counts, receipts = history(home)

    def views():
        for receipt in receipts:
            view = archived(home, receipt["run_id"], registry=True)
            if _completed_receipt(run_path(home, view["run"])) != receipt:
                raise ValueError("Historical receipt changed during registry generation")
            if pages is not None:
                _private_page(pages / (view["run"] + ".html"), render(dict(view, linkedRegistry=True)))
            yield receipt, view

    return catalog(counts, receipts, views(), linked=pages is not None)


def export_registry(home: Path, destination: Path) -> Path:
    """Stage an entire linked snapshot privately. A damaged later run publishes nothing."""
    folder = destination.expanduser().resolve()
    if ROOT in folder.parents or home in folder.parents or folder.exists():
        raise ValueError("Choose a new registry directory outside the checkout and archive")
    with TemporaryDirectory(dir=folder.parent) as tmp:
        pages = Path(tmp) / "pages"
        pages.mkdir(mode=0o700)
        _private_page(pages / "index.html", render_registry(home, pages=pages))
        pages.rename(folder)
    return folder / "index.html"


def dashboard(args, home: Path | None) -> None:
    registry = getattr(args, "registry", False)
    if getattr(args, "pages", None) is not None:
        if not registry:
            raise ValueError("--pages requires --registry")
        print(f"Open {export_registry(home, args.pages).as_uri()}")
        return
    if registry:
        page = render_registry(home)
    elif getattr(args, "stress", False):
        from quantlab.dashboard.stress import render_stress
        page = render_stress()
    elif getattr(args, "lab", False):
        from quantlab.dashboard.lab import render_lab
        page = render_lab()
    elif getattr(args, "portfolio", False):
        from quantlab.dashboard.builder import render_portfolio
        page = render_portfolio()
    elif args.run is not None:
        page = render(archived(home, args.run))
    else:
        from quantlab.dashboard.demo import demo_files
        page = render(payload(demo_files()))
    if args.out:
        path = args.out.expanduser().resolve()
        if path.suffix.lower() != ".html":
            raise ValueError("Choose a new .html file")
        if (registry or args.run) and (ROOT in path.parents or home in path.parents):
            raise ValueError("Save private views outside the checkout and archive")
        _private_page(path, page)
    else:
        fd, name = mkstemp(prefix="quantlab-", suffix=".html")
        path = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            output.write(page)
    print(f"Open {path.as_uri()}")
