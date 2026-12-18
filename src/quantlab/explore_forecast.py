"""One retrospective P22 forecast comparison linked to the verified P20 packet."""

import fcntl
import json
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

from quantlab import explore_robustness, explore_studio, explore_variants, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("forecast", help="Compare two SPY risk forecasts on the existing P20 history")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        command = steps.add_parser(step)
        command.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT, help="Private P20 library")
        if step == "freeze":
            command.add_argument("--robustness-sha256", required=True, help="Original P20 comparison result digest")
        else:
            command.add_argument("--sha256", required=True, help="P22 plan digest" if step == "run" else "P22 result digest")


def _policy(pin, packet):
    body = packet["result"]
    trial = body["rules"]["volatility"]["trial_sha256"]
    source = body["source_sha256"]
    require(packet["research_authorized"] is False and body["research_authorized"] is False
            and all(explore_variants._HASH.fullmatch(k) for k in (pin, source, trial)), "Expected a P20 result")
    return dict(schema=1, robustness_sha256=pin, volatility_sha256=trial,
                original=strategy_walk.policy("volatility", source),
                question="Does recent weighting improve risk forecasts and the net SPY/BIL comparison?",
                candidate="unbiased_weighted_sample_variance", intervals=63, decay="0.94",
                annual_sessions=252, newest_age=0, weight_step="1e-12", extra_slippage_bp=["0", "10"],
                accuracy="annualized_sample_sd_after_fill_through_next_fill",
                primary_loss="equal_window_absolute_error", incomplete="exclude_from_accuracy_only",
                review=["lower_mae", "lower_mae_without_each_fill_year",
                        "no_lower_ending_wealth_and_no_deeper_drawdown_at_both_costs"],
                retrospective=True, research_authorized=False, prospective_approved=False)


def _review(accuracy, rows):
    """A descriptive screen fixed before scoring. Every comparison must be reported."""
    years = {str(year) for year in range(2017, 2026)}
    require(set(accuracy["leave_one_year_out"]) == set(accuracy["by_fill_year"]) == years
            and accuracy["overall"]["window_count"] == 107, "Incomplete forecast review")
    tests = dict(lower_mae=D(accuracy["overall"]["mae_diff"]) < 0,
                 lower_mae_without_each_fill_year=all(
                     D(s["mae_diff"]) < 0 for s in accuracy["leave_one_year_out"].values()))
    for extra in ("0", "10"):
        group = {r["key"]: r["summary"] for r in rows if r["slippage_bp"] == extra}
        old, new = group["baseline"], group["ewma"]
        tests[f"wealth_{5 + int(extra)}bp"] = D(new["ending_wealth_usd"]) >= D(old["ending_wealth_usd"])
        tests[f"drawdown_{5 + int(extra)}bp"] = D(new["max_drawdown"]) <= D(old["max_drawdown"])
    return dict(checks=tests, all_passed=all(tests.values()))


def _evaluate(root, frozen):
    from quantlab import forecast_accuracy, forecast_audit, forecast_model, forecast_portfolio

    policy = frozen["policy"]
    pin = policy["robustness_sha256"]
    source = _get(explore_variants._folder(root / "robustness"), pin)
    require(set(frozen) == {"creator", "frozen_utc", "policy"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(_policy(pin, source)), "Frozen forecast protocol changed")
    packet, trial, panel = explore_robustness.replay_panel(root, pin)
    require(digest(json_bytes(packet)) == pin and digest(json_bytes(trial)) == policy["volatility_sha256"],
            "Historical comparison differs from the frozen source")
    slots = policy["original"]["fills"]
    predictions = forecast_model.predict(panel, slots)
    require(len(predictions) == len(slots) == 108 and all(
        all(forecast[k] == value for k, value in slot.items())
        for forecast, slot in zip(predictions, slots, strict=True)), "Forecast schedule differs")
    accuracy = forecast_accuracy.evaluate(panel, predictions)
    years = {str(y["year"]) for y in policy["original"]["folds"]}
    require(accuracy["forecast_count"] == len(slots) and accuracy["completed_count"] == len(slots) - 1
            and accuracy["excluded_fill_date"] == slots[-1]["fill_date"]
            and set(accuracy["by_fill_year"]) == set(accuracy["leave_one_year_out"]) == years,
            "Incomplete forecast diagnostics")
    forecast_audit.verify_accuracy(panel["SPY"], predictions, accuracy)
    rows, ledgers = forecast_portfolio.compare_ledgers(panel, predictions, trial["result"])
    accounts = {(r["key"], r["slippage_bp"]): r for r in rows}
    require(len(rows) == 6 and set(accounts) == {(k, s) for k in ("baseline", "ewma", "passive")
                                                 for s in policy["extra_slippage_bp"]},
            "Missing or duplicate forecast accounts")
    # Both execution assumptions must reproduce their original P20 ledger.
    reference = {r["key"]: r for r in packet["result"]["rules"]["volatility"]["rows"]}
    for account, extra, original in (("baseline", "0", "base"), ("baseline", "10", "cost"),
                                     ("passive", "0", "passive")):
        require(accounts[account, extra]["ledger_sha256"] == reference[original]["ledger_sha256"],
                "Comparison ledger differs from P20")
    return dict(robustness_sha256=pin, volatility_sha256=policy["volatility_sha256"],
                source_sha256=policy["original"]["source_sha256"], predictions=predictions,
                accuracy=accuracy, accounts=rows, review=_review(accuracy, rows),
                warnings=packet["result"]["warnings"], research_authorized=False, retrospective=True), ledgers


def replay(root, identifier):
    return replay_ledgers(root, identifier)[0]


def replay_ledgers(root, identifier):
    """Rebuild the complete receipt without writing a page or consulting the live library."""
    folder = explore_variants._folder(root / "forecasts")
    stored = _get(folder, identifier)
    key = stored["plan_sha256"]
    plan = _get(folder, key)
    result, policy = stored["result"], plan["policy"]
    require(result["source_sha256"] == policy["original"]["source_sha256"]
            and result["volatility_sha256"] == policy["volatility_sha256"]
            and result["robustness_sha256"] == policy["robustness_sha256"],
            "Forecast receipt links differ from the frozen plan")
    result, ledgers = _evaluate(root, plan)
    packet = dict(schema=1, result=result, plan_sha256=key, research_authorized=False)
    require(digest(json_bytes(packet)) == identifier, "Forecast receipt differs from replay")
    return packet, ledgers


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean checkout for P22")
    if args.step == "freeze":
        pin = args.robustness_sha256
        source = _get(explore_variants._folder(root / "robustness"), pin)
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=_policy(pin, source))
        require(_provenance() == before, "Code changed during freeze")
        return dict(state="FROZEN", sha256=_put(folder, plan), robustness_sha256=pin)
    checking = args.step == "replay"
    if checking:
        packet = replay(root, args.sha256)
    else:
        plan = _get(folder, args.sha256)
        require(before == plan["creator"], "Use the original clean revision for a new run")
        packet = dict(schema=1, result=_evaluate(root, plan)[0], plan_sha256=args.sha256, research_authorized=False)
    key, result = packet["plan_sha256"], packet["result"]
    identifier = digest(json_bytes(packet))
    from quantlab.forecast_report import render
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during forecast verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Forecast receipt changed")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=key, results=str(page), report_sha256=digest(html),
                complete_windows=result["accuracy"]["completed_count"], review=result["review"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "forecasts", create=args.step == "freeze")
    strategies = explore_variants._folder(root / "strategies")
    with (strategies / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
