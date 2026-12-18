"""Freeze and replay a fixed P22 comparison on three other P18 asset histories."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore, explore_forecast, explore_inputs, explore_studio, explore_variants, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance

STUDIES = {"QQQ": "nasdaq", "GLD": "gold", "EFA": "international"}


def arguments(actions):
    parser = actions.add_parser("transfer", help="Repeat the P22 comparison on QQQ, GLD and EFA")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        command = steps.add_parser(step)
        command.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT, help="Private P22 library")
        if step == "freeze":
            command.add_argument("--forecast-sha256", required=True, help="Original P22 result digest")
        else:
            command.add_argument("--sha256", required=True, help="P24 plan digest" if step == "run" else "P24 result digest")


def _policy(root, pin):
    from quantlab import diagnostic_uncertainty, transfer_forecast
    from quantlab.diagnostic_concentration import LOG_TIE

    forecast = _get(explore_variants._folder(root / "forecasts"), pin)
    body = forecast["result"]
    require(forecast["research_authorized"] is False and body["research_authorized"] is False
            and body["retrospective"] is True and len(body["predictions"]) == 108
            and len(body["accounts"]) == 6, "Expected a P22 forecast result")
    folder = explore_variants._folder(root / "studies")
    packet = _get(folder, body["source_sha256"])
    ready = _get(folder, packet["readiness_sha256"])
    require(set(packet["results"]) == set(STUDIES.values()) and tuple(transfer_forecast.SYMBOLS) == ("SPY", *STUDIES),
            "Require all three original P18 studies")
    bundles = {k: ready["studies"][name]["bundle_sha256"] for k, name in STUDIES.items()}
    require(len(set(bundles.values())) == 3 and all(isinstance(h, str) and explore_variants._HASH.fullmatch(h)
                                                   for h in bundles.values()), "Invalid P18 pins")
    return dict(schema=1, forecast_sha256=pin, forecast_plan_sha256=forecast["plan_sha256"],
                source_sha256=body["source_sha256"], readiness_sha256=packet["readiness_sha256"],
                bundles=bundles, quality_sha256=ready["quality_sha256"], checkpoint=ready["checkpoint"],
                question="Does the fixed P22 comparison carry over to the three other P18 exposures?",
                replication="SPY", transfers=list(STUDIES), reserve="BIL", intervals=63, annual_sessions=252,
                weighting="unbiased_weighted_sample_variance", decay="0.94", cap="0.80", volatility_target="0.10",
                fills=strategy_walk.policy("volatility", body["source_sha256"])["fills"],
                starting_cash_usd="10000", costs_bp=[5, 15], terminal_sale=False,
                passive="buy_and_hold_80_20", accuracy="107_complete_fill_to_fill_windows",
                screen="P22_lower_mae_and_all_fill_year_omissions_no_worse_wealth_or_drawdown_at_both_costs",
                aggregation="report_all_three_excluding_SPY_no_selection",
                sensitivity=dict(blocks=list(diagnostic_uncertainty.BLOCKS), seed=diagnostic_uncertainty.SEED,
                                 repetitions=diagnostic_uncertainty.REPLICATES, monthly_log_tie=str(LOG_TIE),
                                 omissions=["best_positive", "best_three_positive", "calendar_2020"]),
                research_authorized=False, retrospective=True, prospective_approved=False)


def _panels(root, policy):
    # P22 replay has already authenticated P18's original results and their links.
    # Verify the underlying terms again as a single universe before any scoring.
    histories, warnings = {}, []
    for symbol, pin in policy["bundles"].items():
        data, inputs = explore_inputs.read_bundle(root / "pins" / pin)
        rows = data["histories"]
        require(inputs["bundle_sha256"] == pin and inputs["quality_sha256"] == policy["quality_sha256"]
                and data["checkpoint"] == policy["checkpoint"] and len(rows) == 3
                and {(h["market"], h["code"]) for h in rows} == {("US", k) for k in (symbol, "SPY", "BIL")},
                "Different P18 bundle, checkpoint or symbols")
        for row in rows:
            prior = histories.setdefault(row["code"], row)
            require(json_bytes(prior) == json_bytes(row), "Shared P18 histories differ across bundles")
        if inputs["database_state"] != "caught_up":
            warnings.append(f"{symbol} bundle · Verified prefix with {inputs['projection_lag_receipts']} receipts pending.")
    days = strategy_walk.sessions()
    report, panel = explore.inspect_panel(dict(histories=list(histories.values()), checkpoint=policy["checkpoint"]), days)
    require(report["state"] == "READY" and report["common_sessions"] == days
            and set(panel) == {"SPY", "BIL", *STUDIES}, "Incomplete P24 universe")
    warnings.extend(report["limitations"])
    for key, item in sorted(report["instruments"].items()):
        warnings.extend(f"{key} · {w}" for w in item["warnings"])
    return panel, warnings


def _replication(original, actual):
    from decimal import Decimal as D, localcontext
    from quantlab.strategy_audit import _same

    def hashes(rows):
        return {(r["key"], r["slippage_bp"]): r["ledger_sha256"] for r in rows}
    require(len(actual["accounts"]) == 6 and len(hashes(actual["accounts"])) == 6
            and hashes(actual["accounts"]) == hashes(original["accounts"])
            and all(json_bytes(actual[k]) == json_bytes(original[k]) for k in ("predictions", "accuracy", "review")),
            "SPY replication differs from P22")
    reference = {(a["key"], a["slippage_bp"]): a for a in original["accounts"]}
    with localcontext(prec=75):
        for account in actual["accounts"]:
            source = reference[account["key"], account["slippage_bp"]]
            summary, old = account["summary"], source["summary"]
            require(account["fee_bp"] == source["fee_bp"] and all(summary[k] == old[k] for k in ("start", "through")),
                    "SPY cost or period differs from P22")
            for k in ("ending_wealth_usd", "total_return", "max_drawdown", "turnover", "cost_usd", "mean_weight"):
                _same(summary[k], D(old["mean_spy_weight" if k == "mean_weight" else k]), "SPY replication " + k)


def _evaluate(root, frozen):
    from quantlab import transfer_audit, transfer_evidence, transfer_forecast, transfer_portfolio

    policy = frozen["policy"]
    pin = policy["forecast_sha256"]
    require(set(frozen) == {"creator", "frozen_utc", "policy"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(_policy(root, pin)), "Frozen transfer protocol changed")
    original = explore_forecast.replay(root, pin)
    require(digest(json_bytes(original)) == pin, "Different P22 input")
    panel, warnings = _panels(root, policy)
    results = {}
    for symbol in transfer_forecast.SYMBOLS:
        pair = {symbol: panel[symbol], "BIL": panel["BIL"]}
        model = transfer_forecast.evaluate(pair, symbol, policy["fills"])
        ledgers = transfer_portfolio.evaluate(pair, symbol, model["predictions"])
        evidence = transfer_evidence.evaluate(symbol, model["accuracy"], ledgers)
        transfer_audit.verify(pair, symbol, model, evidence, ledgers)
        results[symbol] = dict(**model, **evidence)
        if symbol == "SPY":
            _replication(original["result"], results[symbol])
    return dict(forecast_sha256=pin, source_sha256=policy["source_sha256"], bundles=policy["bundles"],
                warnings=warnings, results=results, transfers=policy["transfers"],
                passed=[k for k in policy["transfers"] if results[k]["review"]["all_passed"]],
                retrospective=True, research_authorized=False, prospective_approved=False)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision for a new run")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, identifier):
    folder = explore_variants._folder(root / "transfers")
    stored = _get(folder, identifier)
    key = stored["plan_sha256"]
    policy = _get(folder, key)["policy"]
    require(all(policy[k] == stored["result"][k] for k in ("forecast_sha256", "source_sha256", "bundles", "transfers")),
            "Transfer receipt links differ from the plan")
    packet = _packet(root, folder, key)
    require(digest(json_bytes(packet)) == identifier, "Transfer receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean checkout for P24")
    if args.step == "freeze":
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=_policy(root, args.forecast_sha256))
        require(_provenance() == before, "Code changed during freeze")
        return dict(state="FROZEN", sha256=_put(folder, plan), forecast_sha256=args.forecast_sha256)
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    from quantlab.transfer_report import render
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during transfer verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Transfer receipt changed")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                forecast_sha256=packet["result"]["forecast_sha256"], passed=packet["result"]["passed"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "transfers", create=args.step == "freeze")
    strategies = explore_variants._folder(root / "strategies")
    with (strategies / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
