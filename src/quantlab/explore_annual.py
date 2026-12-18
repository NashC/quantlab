"""P26 walk-forward annual allocation study on the verified P25 archive."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_allocations, explore_studio, explore_transfer, explore_variants, strategy_walk
from quantlab.allocation_grid import WEIGHTS
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance
from quantlab.transfer_forecast import SYMBOLS


def arguments(actions):
    parser = actions.add_parser("annual", help="Test January allocations chosen from three prior years")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT, help="Private P25 library")
        if step == "freeze":
            item.add_argument("--allocation-sha256", required=True, help="Original P25 result digest")
        else:
            item.add_argument("--sha256", required=True, help="P26 plan digest" if step == "run" else "P26 result digest")


def _policy(root, pin):
    folder = explore_variants._folder(root / "allocations")
    packet = _get(folder, pin)
    body = packet["result"]
    parent = _get(folder, packet["plan_sha256"])["policy"]
    days = strategy_walk.sessions()
    schedule = strategy_walk.schedule(days, "volatility")
    require(parent["reset_dates"] == [s["fill_date"] for s in schedule]
            and parent["fee_bp"] == "5" and parent["extra_slippage_bp"] == ["0", "10"]
            and parent["starting_cash_usd"] == "10000" and parent["terminal_sale"] is False,
            "Incorrect P25 training calendar or costs")
    require(packet["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and set(body["results"]) == set(SYMBOLS)
            and all(parent[k] == body[k] for k in ("transfer_sha256", "source_sha256", "fixed_percent"))
            and parent["fixed_percent"] == list(WEIGHTS) and parent["rolling_months"] == 36
            and parent["tie_tolerance"] == "1e-40" and parent["comparison"] == "ewma"
            and parent["reserve"] == "BIL" and parent["symbols"] == list(SYMBOLS)
            and all([c["cost_bp"] for c in cases] == [5, 15] for cases in body["results"].values()),
            "Expected the original P25 result and plan")
    fills = [s for s in schedule if s["fill_date"] >= "2020"]
    require(len(fills) == 72, "Expected six allocation years")
    return dict(schema=1, allocation_sha256=pin, allocation_plan_sha256=packet["plan_sha256"],
                transfer_sha256=parent["transfer_sha256"], source_sha256=parent["source_sha256"],
                symbols=list(SYMBOLS), reserve="BIL", fixed_percent=list(WEIGHTS),
                question="Could annual choices from past drawdowns match the recent forecast?",
                selection="highest_weight_prior_drawdown_at_most_ewma", fallback_percent=0,
                training_cost_bp=5, training_calendar_years=3, tie_tolerance="1e-40",
                years=list(range(2020, 2026)), fills=fills, through=days[-1],
                accounts=["annual", "initial", "ewma", "passive"], starting_cash_usd="10000",
                fee_bp="5", extra_slippage_bp=["0", "10"], terminal_sale=False,
                retrospective=True, research_authorized=False, prospective_approved=False)


def _choices(pair, symbol, predictions, training):
    from quantlab import allocation_grid, annual_selection

    choices = annual_selection.select(training["analysis"], strategy_walk.sessions())
    # Bind the independent daily reconstruction to the exact training accounts.
    ledgers = allocation_grid.evaluate(pair, symbol, predictions, "0")
    require(set(training["accounts"]) == set(ledgers) and all(
        digest(json_bytes(rows)) == training["accounts"][key]["ledger_sha256"]
        for key, rows in ledgers.items()), "Training accounts differ from P25")
    annual_selection.verify(choices, ledgers)
    return choices


def _evaluate(root, frozen):
    from quantlab import annual_accounts, annual_evidence

    policy = frozen["policy"]
    pin = policy["allocation_sha256"]
    require(set(frozen) == {"creator", "frozen_utc", "policy"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(_policy(root, pin)), "Annual allocation protocol changed")
    original = explore_allocations.replay(root, pin)
    require(digest(json_bytes(original)) == pin, "Changed P25 result")
    source = _get(root / "transfers", policy["transfer_sha256"])
    plan = _get(root / "transfers", source["plan_sha256"])
    panel, warnings = explore_transfer._panels(root, plan["policy"])
    require(warnings == original["result"]["warnings"], "Changed P25 data warnings")
    results = {}
    for symbol in SYMBOLS:
        pair = {symbol: panel[symbol], "BIL": panel["BIL"]}
        predictions = source["result"]["results"][symbol]["predictions"]
        training = original["result"]["results"][symbol][0]
        choices = _choices(pair, symbol, predictions, training)
        cases = []
        for slip in policy["extra_slippage_bp"]:
            ledgers = annual_accounts.evaluate(pair, symbol, predictions, choices, slip)
            cases.append(annual_evidence.evaluate(symbol, slip, ledgers))
        results[symbol] = dict(choices=choices, cases=cases)
    return dict(allocation_sha256=pin, source_sha256=policy["source_sha256"], warnings=warnings,
                results=results, retrospective=True, research_authorized=False, prospective_approved=False)


def _packet(root, folder, key, creator=None):
    frozen = _get(folder, key)
    if creator is not None:
        require(creator == frozen["creator"], "Run with the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, frozen), research_authorized=False)


def replay(root, identifier):
    folder = explore_variants._folder(root / "annual")
    saved = _get(folder, identifier)
    packet = _packet(root, folder, saved["plan_sha256"])
    require(digest(json_bytes(packet)) == identifier, "Annual receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean checkout for P26")
    if args.step == "freeze":
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=_policy(root, args.allocation_sha256))
        require(_provenance() == before, "Code changed during freeze")
        return dict(state="FROZEN", sha256=_put(folder, plan), allocation_sha256=args.allocation_sha256)
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    from quantlab.annual_report import render
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during annual verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Annual receipt changed")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                allocation_sha256=packet["result"]["allocation_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "annual", create=args.step == "freeze")
    strategies = explore_variants._folder(root / "strategies")
    with (strategies / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
