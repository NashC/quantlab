"""P25 retrospective fixed allocations against the verified P24 forecasts."""

import fcntl
import json
from datetime import datetime, timedelta
from decimal import Context, Decimal as D, localcontext
from pathlib import Path

from quantlab import explore_studio, explore_transfer, explore_variants, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance
from quantlab.strategy_audit import _same
from quantlab.transfer_forecast import SYMBOLS

REFERENCES = ("ewma", "baseline", "passive")


def arguments(actions):
    parser = actions.add_parser("allocations", help="Compare the P24 forecasts with fixed monthly ETF weights")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        command = steps.add_parser(step)
        command.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT, help="Private P24 library")
        if step == "freeze":
            command.add_argument("--transfer-sha256", required=True, help="P24 result digest")
        else:
            command.add_argument("--sha256", required=True, help="P25 plan digest" if step == "run" else "P25 result digest")


def _policy(root, pin):
    from quantlab.allocation_grid import WEIGHTS

    folder = explore_variants._folder(root / "transfers")
    receipt = _get(folder, pin)
    body = receipt["result"]
    policy = _get(folder, receipt["plan_sha256"])["policy"]
    schedule = strategy_walk.schedule(strategy_walk.sessions(), "volatility")
    fills = [s["fill_date"] for s in schedule]
    require(receipt["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and set(body["results"]) == set(SYMBOLS)
            and all(body[k] == policy[k] for k in ("forecast_sha256", "source_sha256", "bundles", "transfers"))
            and policy["costs_bp"] == [5, 15] and policy["starting_cash_usd"] == "10000"
            and policy["terminal_sale"] is False and policy["reserve"] == "BIL"
            and body["transfers"] == list(SYMBOLS[1:]) and set(body["bundles"]) == set(SYMBOLS[1:])
            and policy["fills"] == schedule and len(fills) == 108,
            "Expected the original four-ETF P24 result and plan")
    return dict(schema=1, transfer_sha256=pin, transfer_plan_sha256=receipt["plan_sha256"],
                source_sha256=body["source_sha256"], forecast_sha256=body["forecast_sha256"],
                question="Did any fixed ETF allocation match or beat recent weighting on both wealth and drawdown?",
                symbols=list(SYMBOLS), reserve="BIL", fixed_percent=list(WEIGHTS), reset_dates=fills,
                references=list(REFERENCES), comparison="ewma", starting_cash_usd="10000", terminal_sale=False,
                fee_bp="5", extra_slippage_bp=["0", "10"], tie_tolerance="1e-40",
                criterion="at_least_same_growth_and_no_deeper_daily_drawdown_including_ties",
                rolling_months=36, step_months=1, rolling_start="previous_close_or_original_cash",
                retrospective=True, research_authorized=False, prospective_approved=False)


def _replicate(accounts, summaries, slip):
    rows = [r for r in accounts if r["slippage_bp"] == slip]
    require(len(rows) == 3 and {r["key"] for r in rows} == set(REFERENCES), "Incomplete P24 controls")
    for row in rows:
        stats = summaries[row["key"]]
        require(row["fee_bp"] == "5" and row["ledger_sha256"] == stats["ledger_sha256"],
                "Reconstructed account differs from P24")
        for name in ("ending_wealth_usd", "max_drawdown", "mean_weight", "total_return", "turnover", "cost_usd"):
            _same(stats[name], D(row["summary"][name]), "P24 " + name)


def _check(summaries, analysis, policy):
    fixed = [f"fixed_{w}" for w in policy["fixed_percent"]]
    controls = set(fixed) | {"baseline", "passive"}
    full = analysis["full"]
    require(set(summaries) == controls | {"ewma"} and set(full["pairs"]) == controls
            and set(analysis["rolling_counts"]) == controls and len(analysis["windows"]) == 73
            and D(analysis["tolerance"]) == D(policy["tie_tolerance"]), "Incomplete allocation comparisons")
    candidate = summaries["ewma"]
    for key, pair in full["pairs"].items():
        control = summaries[key]
        _same(pair["relative_growth"], D(candidate["ending_wealth_usd"]) / D(control["ending_wealth_usd"]) - 1,
              "allocation relative growth")
        _same(pair["drawdown_relief"], D(control["max_drawdown"]) - D(candidate["max_drawdown"]),
              "allocation drawdown relief")
    require([w["start"] for w in analysis["windows"]] == policy["reset_dates"][:73],
            "Incorrect rolling window starts")
    for period in (full, *analysis["windows"]):
        require(set(period["pairs"]) == controls and period["fixed_no_worse"] == [
            k for k in fixed if period["pairs"][k]["outcome"] in ("control", "tie")],
            "Inconsistent fixed allocation comparison")
    require(analysis["any_fixed_windows"] == sum(bool(w["fixed_no_worse"]) for w in analysis["windows"]),
            "Inconsistent rolling results")


def _case(panel, symbol, original, slip, policy):
    from quantlab import allocation_audit, allocation_grid, allocation_stats, allocation_tradeoffs

    predictions = original["predictions"]
    ledgers = allocation_grid.evaluate(panel, symbol, predictions, slip)
    summaries = allocation_stats.evaluate(panel, symbol, predictions, slip, ledgers)
    with localcontext(Context(prec=75)):
        _replicate(original["accounts"], summaries, slip)
        analysis = allocation_tradeoffs.evaluate(ledgers)
        _check(summaries, analysis, policy)
        allocation_audit.verify(panel, symbol, slip, ledgers, summaries, analysis)
    return dict(cost_bp=5 + int(slip), accounts=summaries, analysis=analysis)


def _evaluate(root, frozen):
    policy = frozen["policy"]
    pin = policy["transfer_sha256"]
    require(set(frozen) == {"creator", "frozen_utc", "policy"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(_policy(root, pin)), "Frozen allocation protocol changed")
    original = explore_transfer.replay(root, pin)
    require(digest(json_bytes(original)) == pin, "Source transfer changed")
    plan = _get(root / "transfers", policy["transfer_plan_sha256"])
    panel, warnings = explore_transfer._panels(root, plan["policy"])
    require(warnings == original["result"]["warnings"], "Source warnings differ from P24")
    results = {}
    for symbol in policy["symbols"]:
        pair = {symbol: panel[symbol], "BIL": panel["BIL"]}
        anchor = original["result"]["results"][symbol]
        results[symbol] = [_case(pair, symbol, anchor, slip, policy) for slip in policy["extra_slippage_bp"]]
    return dict(transfer_sha256=pin, source_sha256=policy["source_sha256"], warnings=warnings,
                fixed_percent=policy["fixed_percent"], results=results, retrospective=True,
                research_authorized=False, prospective_approved=False)


def _packet(root, folder, key, creator=None):
    frozen = _get(folder, key)
    if creator is not None:
        require(creator == frozen["creator"], "Use the original clean revision for a new run")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, frozen), research_authorized=False)


def replay(root, identifier):
    folder = explore_variants._folder(root / "allocations")
    stored = _get(folder, identifier)
    key = stored["plan_sha256"]
    policy = _get(folder, key)["policy"]
    require(all(policy[k] == stored["result"][k] for k in ("transfer_sha256", "source_sha256", "fixed_percent")),
            "Allocation receipt links differ from the plan")
    packet = _packet(root, folder, key)
    require(digest(json_bytes(packet)) == identifier, "Allocation receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean checkout for P25")
    if args.step == "freeze":
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=_policy(root, args.transfer_sha256))
        require(_provenance() == before, "Code changed during freeze")
        return dict(state="FROZEN", sha256=_put(folder, plan), transfer_sha256=args.transfer_sha256)
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    from quantlab.allocation_report import render
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during allocation verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Allocation receipt changed")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                transfer_sha256=packet["result"]["transfer_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "allocations", create=args.step == "freeze")
    strategies = explore_variants._folder(root / "strategies")
    with (strategies / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
