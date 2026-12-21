"""Offline exploration using a pinned EODHD export, independent of formal study releases."""

import json
from datetime import date
from pathlib import Path

from quantlab import research_engine
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.history_sources import _read, _unique
from quantlab.lineage import _provenance
from quantlab.records import record


def arguments(commands):
    parser = commands.add_parser("explore", help="Screen or compare historical US ETF portfolios offline")
    actions = parser.add_subparsers(dest="operation", required=True)
    panel = actions.add_parser("panel-check", help="Check a pinned batch without seeing results")
    for name in ("plan", "bundle", "out"):
        panel.add_argument("--"+name, type=Path, required=True)
    panel.add_argument("--handoff-sha256")
    delta = actions.add_parser("coverage-delta", help="Reconcile consecutive ETF coverage snapshots")
    for name in ("previous", "current", "out"):
        delta.add_argument("--"+name, type=Path, required=True)
    from quantlab import explore_forecast, explore_observation, explore_robustness, explore_strategy, explore_studies
    from quantlab import explore_allocations, explore_annual, explore_diagnostics, explore_transfer
    from quantlab import explore_dynamic, explore_equity, explore_history, explore_multi
    from quantlab import explore_resilience
    from quantlab import explore_downside, explore_tails
    from quantlab import explore_blend
    from quantlab import explore_chrono
    from quantlab import explore_general
    from quantlab import explore_overlays
    from quantlab import explore_mix
    explore_mix.arguments(actions)
    from quantlab import explore_matched
    explore_matched.arguments(actions)
    from quantlab import explore_friction
    explore_friction.arguments(actions)
    from quantlab import explore_bands
    explore_bands.arguments(actions)
    from quantlab import explore_bond_check
    explore_bond_check.arguments(actions)
    from quantlab import explore_fees
    explore_fees.arguments(actions)
    from quantlab import explore_liquidity
    explore_liquidity.arguments(actions)
    from quantlab import explore_quote_plan
    explore_quote_plan.arguments(actions)
    from quantlab import explore_quote_pilot
    explore_quote_pilot.arguments(actions)
    from quantlab import explore_delay
    explore_delay.arguments(actions)
    from quantlab import explore_feedback
    explore_feedback.arguments(actions)
    from quantlab import explore_influence
    explore_influence.arguments(actions)
    from quantlab import explore_missed
    explore_missed.arguments(actions)
    from quantlab import explore_semideviation
    explore_semideviation.arguments(actions)
    from quantlab import explore_downmatch
    explore_downmatch.arguments(actions)
    from quantlab import explore_reserves
    explore_reserves.arguments(actions)
    from quantlab import explore_momentum
    explore_momentum.arguments(actions)
    from quantlab import explore_exposure
    explore_exposure.arguments(actions)
    from quantlab import archive_readiness, explore_studio_rule
    archive_readiness.arguments(actions)
    explore_studio_rule.arguments(actions)
    explore_overlays.arguments(actions)
    explore_general.arguments(actions)
    explore_chrono.arguments(actions)
    explore_blend.arguments(actions)
    explore_tails.arguments(actions)
    explore_downside.arguments(actions)
    explore_resilience.arguments(actions)
    explore_dynamic.arguments(actions)
    explore_history.arguments(actions)
    explore_equity.arguments(actions)
    explore_multi.arguments(actions)
    explore_annual.arguments(actions)
    explore_allocations.arguments(actions)
    explore_transfer.arguments(actions)
    explore_diagnostics.arguments(actions)
    explore_forecast.arguments(actions)
    explore_observation.arguments(actions)
    explore_robustness.arguments(actions)
    explore_strategy.arguments(actions)
    explore_studies.arguments(actions)
    search = actions.add_parser("search", help="Screen the archive for candidate US ETFs")
    search.add_argument("--symbols", nargs="+", help="Also check an exact shortlist of up to 12 symbols")
    pin = actions.add_parser("pin", help="Freeze and verify a private v2 export for offline use")
    source = pin.add_mutually_exclusive_group(required=True)
    source.add_argument("--address", action="append", dest="addresses", help="Repeat for each US:CODE")
    source.add_argument("--dataset", type=Path, help="Existing v2 world_clean_dataset artifact")
    for item in search, pin:
        item.add_argument("--database", type=Path, help="Verified worldwide DuckDB projection")
        item.add_argument("--quality-snapshot", type=Path, help="Matching private batch-quality.json.gz")
    check = actions.add_parser("check", help="Check a pinned panel without scoring a portfolio")
    compare = actions.add_parser("run", help="Check and simulate portfolio configurations in one command")
    compare.add_argument("--config", type=Path, help="Engine JSON configuration (default: quarterly QQQ/BIL example)")
    studio = actions.add_parser("studio", help="Open the local interactive ETF backtester")
    studio.add_argument("--out", type=Path, help="Private run library (default ~/.quantlab/history/exploration-p17)")
    studio.add_argument("--port", type=int, default=0, help="Loopback port, automatically selected by default")
    studio.add_argument("--open-browser", action="store_true", help="Open the local address in your browser")
    studio.add_argument("--database", type=Path)
    studio.add_argument("--quality-snapshot", type=Path)
    studio.add_argument("--bundle", type=Path, help="Use only a previously pinned ETF bundle")
    studio.add_argument("--handoff-sha256", help="Independent manifest digest for a Data handoff")
    workspace = actions.add_parser("workspace", help="Verify a saved QQQ/BIL comparison and export offline HTML")
    workspace.add_argument("--receipt", required=True, type=Path, help="Recorded run or data check")
    for item in check, compare, workspace:
        item.add_argument("--bundle", type=Path, required=True)
        item.add_argument("--handoff-sha256", help="Independent manifest digest for a Data handoff")
    for item in search, check, compare:
        item.add_argument("--start", required=True, type=date.fromisoformat)
        item.add_argument("--through", required=True, type=date.fromisoformat)
    for item in search, pin, check, compare, workspace:
        item.add_argument("--out", required=True, type=Path, help="New private JSON file, or parent directory for pin")


def sessions_for(start, through):
    if start >= through:
        raise ValueError("Choose an opening close before the final close")
    calendar = xnys(start, through)
    days = [s.date().isoformat() for s in calendar.sessions_in_range(start, through)]
    if len(days) < 2 or days[0] != start.isoformat() or days[-1] != through.isoformat():
        raise ValueError("Both endpoints must be XNYS trading sessions")
    return days


def inspect_panel(dataset, sessions):
    from quantlab import explore_eligibility, explore_returns

    instruments, panel, identities = {}, {}, {}
    common = set(sessions)
    for history in dataset["histories"]:
        code = history["code"]
        address = f"{history['market']}:{code}"
        report, terms = explore_eligibility.assess(history, sessions)
        instruments[address] = report
        common.difference_update(report["missing_sessions"], report["unusable_sessions"])
        listing = history["listing"]
        report["listing"] = listing
        report["source_findings"] = history["source_findings"]
        isin = (listing.get("isin") or "").strip().upper()
        if isin:
            previous = identities.setdefault(isin, address)
            if previous != address:
                report["blockers"].append(f"Same ISIN as {previous}")
                instruments[previous]["blockers"].append(f"Same ISIN as {address}")
        if terms:
            diagnostics, rows = explore_returns.reconstruct(terms)
            report["adjustments"] = diagnostics
            report["blockers"].extend(diagnostics["blockers"])
            report["warnings"].extend(diagnostics["warnings"])
            if rows:
                panel[code] = rows
    blocked = any(item["blockers"] for item in instruments.values())
    result = dict(state="BLOCKED" if blocked else "READY", research_authorized=False,
                  start=sessions[0], through=sessions[-1], calendar="XNYS",
                  expected_sessions=len(sessions), common_sessions=sorted(common),
                  checkpoint=dataset["checkpoint"], instruments=instruments,
                  limitations=["Single-provider retrospective ETF history with a fixed universe.",
                               "No event assumed when a received action response lists none.",
                               "Fractional ex-date reinvestment and modeled execution costs."])
    return result, {} if blocked else panel


def example_config():
    weights = {"QQQ": "0.8", "BIL": "0.2"}
    return dict(schema=1, starting_cash_usd="10000", fee_bp="5", slippage_bp="0", benchmark="hold",
                rolling_sessions=252, stress=[], portfolios={
                    "hold": dict(weights=weights, frequency="buy_and_hold"),
                    "reset": dict(weights=weights, frequency="quarterly"),
                })


def describe_inputs(report, inputs):
    report.update(schema=1, **inputs)
    if inputs["database_state"] != "caught_up":
        report["limitations"].append(
            f"Verified prefix only. Projection lag at capture was {inputs['projection_lag_receipts']} receipts.")


def replay(dataset, inputs, receipt, *, legacy=False):
    """Recompute the diagnostics and compare all ledger fields before displaying anything."""
    require(receipt["research_authorized"] is False and type(receipt["schema"]) is int
            and receipt["schema"] == 1, "Unsupported receipt")
    require(receipt["bundle_sha256"] == inputs["bundle_sha256"], "Receipt belongs to another bundle")
    sessions = sessions_for(date.fromisoformat(receipt["start"]), date.fromisoformat(receipt["through"]))
    report, panel = inspect_panel(dataset, sessions)
    describe_inputs(report, inputs)
    if not legacy:
        for field, value in report.items():
            if field != "state":
                require(json_bytes(receipt[field]) == json_bytes(value), f"Receipt differs on {field}")
        expected = set(report) | {"provenance"}
        if receipt["state"] == "EXPLORATORY":
            expected.update(("config", "result", "result_sha256"))
        elif receipt["state"] == "BLOCKED" and "config" in receipt:
            expected.add("config")
        require(set(receipt) == expected, "Unexpected or missing receipt fields")
    else:
        require(inputs["input_format"] == "local_pin" and "input_format" not in receipt
                and receipt["checkpoint"] == report["checkpoint"]
                and receipt["common_sessions"] == sessions, "Legacy receipt differs from the pin")
    if not panel or receipt["state"] == "READY":
        require(receipt["state"] == report["state"] and not {"result", "result_sha256"} & receipt.keys(),
                "A blocked or unscored receipt cannot contain results")
        return report
    require(receipt["state"] == "EXPLORATORY" and json_bytes(receipt["config"]) == json_bytes(example_config()),
            "This workspace supports the recorded QQQ/BIL comparison")
    result = research_engine.simulate(panel, receipt["config"])
    require(digest(json_bytes(result)) == receipt["result_sha256"]
            and json_bytes(result) == json_bytes(receipt["result"]), "Ledger or result differs from replay")
    report.update(state="EXPLORATORY", config=receipt["config"], result=result, result_sha256=receipt["result_sha256"])
    return report


def _execute(args):
    from quantlab import explore_inputs, explore_search, world_trade_dates

    if args.operation in ("pin", "search"):
        database = args.database or world_trade_dates.DEFAULT_DATABASE
        quality = args.quality_snapshot or world_trade_dates.DEFAULT_QUALITY
        if args.operation == "pin":
            bundle = explore_inputs.pin(database, quality, args.out, addresses=args.addresses,
                                        dataset_path=args.dataset)
            return dict(state="PINNED", bundle=str(bundle), research_authorized=False)
        return explore_search.search(database, quality, sessions_for(args.start, args.through),
                                     args.symbols, inspect_panel)

    dataset, inputs = explore_inputs.read_bundle(args.bundle, args.handoff_sha256)
    report, panel = inspect_panel(dataset, sessions_for(args.start, args.through))
    describe_inputs(report, inputs)
    report["provenance"] = _provenance()
    if args.operation == "run":
        config = (json.loads(_read(args.config), object_pairs_hook=_unique)
                  if args.config else example_config())
        report["config"] = config
        if panel:
            result = research_engine.simulate(panel, config)
            report.update(state="EXPLORATORY", result=result, result_sha256=digest(json_bytes(result)))
    return report


def run(args, home):
    import duckdb
    from quantlab.explore_inputs import private_output

    try:
        if args.operation == "panel-check":
            from quantlab.panel_check import check
            report = check(json.loads(_read(args.plan), object_pairs_hook=_unique),
                           args.bundle, args.handoff_sha256)
            record(private_output(args.out), report)
            print(json.dumps(dict(state=report["state"], sessions=len(report["common_sessions"]),
                                  expected=report["expected_sessions"], sha256=digest(json_bytes(report)),
                                  research_authorized=False)))
            return
        if args.operation == "coverage-delta":
            from quantlab.coverage_delta import compare
            report = compare(args.previous, args.current)
            record(private_output(args.out), report)
            print(json.dumps({k:{key:len(value) if isinstance(value,list) else value
                                 for key,value in row.items()} for k,row in report["horizons"].items()}, indent=2))
            return
        if args.operation == "missed-resets":
            from quantlab.explore_missed import run as missed_resets
            return missed_resets(args)
        if args.operation == "downside-weights":
            from quantlab.explore_semideviation import run as downside_weights
            return downside_weights(args)
        if args.operation == "downside-match":
            from quantlab.explore_downmatch import run as downside_match
            return downside_match(args)
        if args.operation == "archive-readiness":
            from quantlab.archive_readiness import run as readiness_inventory
            return readiness_inventory(args)
        if args.operation == "studio-rule":
            from quantlab.explore_studio_rule import run as studio_rule
            return studio_rule(args)
        if args.operation == "exposure-match":
            from quantlab.explore_exposure import run as exposure_match
            return exposure_match(args)
        if args.operation == "momentum-transfer":
            from quantlab.explore_momentum import run as momentum_transfer
            return momentum_transfer(args)
        if args.operation == "fixed-reserves":
            from quantlab.explore_reserves import run as fixed_reserves
            return fixed_reserves(args)
        if args.operation == "reset-influence":
            from quantlab.explore_influence import run as reset_influence
            return reset_influence(args)
        if args.operation == "threshold-feedback":
            from quantlab.explore_feedback import run as threshold_feedback
            return threshold_feedback(args)
        if args.operation == "execution-delay":
            from quantlab.explore_delay import run as execution_delay
            return execution_delay(args)
        if args.operation == "quote-pilot":
            from quantlab.explore_quote_pilot import run as quote_pilot
            return quote_pilot(args)
        if args.operation == "quote-plan":
            from quantlab.explore_quote_plan import run as quote_plan
            return quote_plan(args)
        if args.operation == "liquidity":
            from quantlab.explore_liquidity import run as liquidity
            return liquidity(args)
        if args.operation == "fees":
            from quantlab.explore_fees import run as fees
            return fees(args)
        if args.operation == "bond-check":
            from quantlab.explore_bond_check import run as bond_check
            return bond_check(args)
        if args.operation == "bands":
            from quantlab.explore_bands import run as bands
            return bands(args)
        if args.operation == "friction":
            from quantlab.explore_friction import run as friction
            return friction(args)
        if args.operation == "matched":
            from quantlab.explore_matched import run as matched
            return matched(args)
        if args.operation == "mix":
            from quantlab.explore_mix import run as mix
            return mix(args)
        if args.operation == "overlays":
            from quantlab.explore_overlays import run as overlays
            return overlays(args)
        if args.operation == "general":
            from quantlab.explore_general import run as general
            return general(args)
        if args.operation == "chrono":
            from quantlab.explore_chrono import run as chrono
            return chrono(args)
        if args.operation == "blend":
            from quantlab.explore_blend import run as blend
            return blend(args)
        if args.operation == "tails":
            from quantlab.explore_tails import run as tails
            return tails(args)
        if args.operation == "downside":
            from quantlab.explore_downside import run as downside
            return downside(args)
        if args.operation == "resilience":
            from quantlab.explore_resilience import run as resilience
            return resilience(args)
        if args.operation == "dynamic":
            from quantlab.explore_dynamic import run as dynamic
            return dynamic(args)
        if args.operation == "history":
            from quantlab.explore_history import run as history
            return history(args)
        if args.operation == "equity":
            from quantlab.explore_equity import run as equity
            return equity(args)
        if args.operation == "multi":
            from quantlab.explore_multi import run as multi
            return multi(args)
        if args.operation == "annual":
            from quantlab.explore_annual import run as annual
            return annual(args)
        if args.operation == "allocations":
            from quantlab.explore_allocations import run as allocations
            return allocations(args)
        if args.operation == "transfer":
            from quantlab.explore_transfer import run as transfer
            return transfer(args)
        if args.operation == "diagnostics":
            from quantlab.explore_diagnostics import run as diagnostics
            return diagnostics(args)
        if args.operation == "forecast":
            from quantlab.explore_forecast import run as forecast
            return forecast(args)
        if args.operation == "observation":
            from quantlab.explore_observation import run as observation
            return observation(args)
        if args.operation == "robustness":
            from quantlab.explore_robustness import run as robust
            return robust(args)
        if args.operation == "strategy":
            from quantlab.explore_strategy import run as strategy
            return strategy(args)
        if args.operation == "studies":
            from quantlab.explore_studies import run as studies
            return studies(args)
        if args.operation == "studio":
            from quantlab.explore_studio import serve
            return serve(args)
        private_output(args.out)
        if args.operation == "workspace":
            from quantlab.explore_workspace import export
            return export(args)
        report = _execute(args)
    except duckdb.Error as exc:
        raise ValueError(f"Cannot read the requested archive checkpoint: {exc}") from exc
    if args.operation == "pin":
        print(json.dumps(report, indent=2))
        return
    record(args.out, report)
    summary = dict(state=report["state"], output=str(args.out), research_authorized=False)
    if "bundle_sha256" in report:
        summary.update(input_format=report["input_format"], bundle_sha256=report["bundle_sha256"],
                       database_state=report["database_state"], projection_lag_receipts=report["projection_lag_receipts"])
    if args.operation == "search":
        summary.update(examined=report["examined"], candidates=report["candidates"],
                       candidate_population=report["candidate_population"], unavailable=report["unavailable"])
        if report.get("blockers"):
            summary["blockers"] = report["blockers"]
    diagnostics = report.get("panel", report)
    if "common_sessions" in diagnostics:
        summary.update(common_sessions=len(diagnostics["common_sessions"]),
                       warnings={key: item["warnings"] for key, item in diagnostics["instruments"].items()
                                 if item["warnings"]},
                       blockers={key: item["blockers"][:3] for key, item in diagnostics["instruments"].items()
                                 if item["blockers"]})
    if "result" in report:
        summary["result_sha256"] = report["result_sha256"]
        fields = ("ending_wealth_usd", "cagr", "max_drawdown", "cost_usd", "turnover")
        summary["portfolios"] = {name: {field: metrics[field] for field in fields}
                                 for name, metrics in report["result"]["summary"].items()}
    print(json.dumps(summary, indent=2))
    if report["state"] == "BLOCKED":
        raise SystemExit(2)
