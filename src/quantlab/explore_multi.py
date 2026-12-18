"""P27 fixed-universe, walk-forward ETF study using an immutable local archive."""

import fcntl
import json
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

from quantlab import explore_inputs, explore_studio, explore_variants, strategy_walk, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance

UNIVERSE = {
    "SPY": "US large stocks", "IWM": "US small stocks", "EFA": "Developed ex-US stocks",
    "EEM": "Emerging stocks", "VNQ": "US real estate", "AGG": "US aggregate bonds",
    "TLT": "Long Treasuries", "TIP": "Inflation-linked bonds", "LQD": "Corporate bonds",
    "GLD": "Gold", "DBC": "Commodities", "BIL": "Treasury bills",
}


def arguments(actions):
    parser = actions.add_parser("multi", help="Screen and compare diversified ETF portfolios offline")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        if step == "freeze":
            item.add_argument("--bundle-sha256", help="Reuse a specific private 12-ETF pin")
            item.add_argument("--database", type=Path)
            item.add_argument("--quality-snapshot", type=Path)
        else:
            item.add_argument("--sha256", required=True, help="Plan digest" if step == "run" else "Result digest")


def _screen(root, pin, *, days=None):
    from quantlab import explore

    require(isinstance(pin, str) and explore_variants._HASH.fullmatch(pin), "Invalid multi-asset bundle ID")
    data, inputs = explore_inputs.read_bundle(explore_variants._folder(root / "pins") / pin)
    if days is None:
        days = strategy_walk.sessions()
    scope = sorted("US:" + s for s in UNIVERSE)
    require(inputs["bundle_sha256"] == pin and data["scope"] == scope, "Expected the complete P27 universe")
    report, panel = explore.inspect_panel(data, days)
    require(sorted(report["instruments"]) == scope, "Incomplete ETF assessment")
    instruments = {}
    for symbol, exposure in UNIVERSE.items():
        item = report["instruments"]["US:" + symbol]
        instruments[symbol] = dict(exposure=exposure, observed=item["observed_sessions"],
                                   missing=len(item["missing_sessions"]), unusable=len(item["unusable_sessions"]),
                                   blockers=item["blockers"], warnings=item["warnings"])
    ready = report["state"] == "READY"
    require(not ready or all(r["observed"] == len(days) and r["missing"] == r["unusable"] == 0
                             for r in instruments.values()), "Incomplete P27 session coverage")
    require(not ready or (set(panel) == set(UNIVERSE) and report["common_sessions"] == days
                          and not any(v["blockers"] for v in instruments.values())), "Incomplete P27 calendar")
    return dict(state=report["state"], inputs=inputs, checkpoint=data["checkpoint"],
                start=days[0], through=days[-1], expected=len(days), common=len(report["common_sessions"]),
                instruments=instruments, limitations=report["limitations"], research_authorized=False), panel


def _policy(screen):
    return dict(schema=1, question="Did diversification or risk weighting improve wealth and maximum drawdown?",
                screen=screen, reserve="BIL", reserve_weight="0.20", cash_usd="10000",
                start="2020-01-02", through="2025-12-31", lookback=252, diagonal_shrinkage="0.20",
                frequency="first_monthly_close_after_signal", fee_bp="5", slippage_bp=["0", "10"],
                controls=["monthly_80_SPY_20_BIL", "hold_80_SPY_20_BIL"], terminal_sale=False,
                methods=["equal", "inverse", "parity"], stress=["2020 Q1", "2022", "2025 Q2"],
                rolling_sessions=252, retrospective=True, research_authorized=False, prospective_approved=False)


def _freeze(root, folder, args, before):
    pin = args.bundle_sha256
    if pin is None:
        path = explore_inputs.pin(args.database or world_trade_dates.DEFAULT_DATABASE,
                                  args.quality_snapshot or world_trade_dates.DEFAULT_QUALITY,
                                  explore_variants._folder(root / "pins", create=True),
                                  addresses=sorted("US:" + s for s in UNIVERSE))
        pin = path.name
    else:
        require(args.database is None and args.quality_snapshot is None, "Choose an existing pin or the live archive")
    screen, _ = _screen(root, pin)
    require(_provenance() == before, "Checkout changed during the screen")
    if screen["state"] != "READY":
        return dict(state="BLOCKED", screen_sha256=_put(folder, screen), bundle_sha256=pin,
                    blocked=[s for s, row in screen["instruments"].items() if row["blockers"]])
    plan = dict(policy=_policy(screen), creator=before, frozen_utc=now().isoformat())
    return dict(state="FROZEN", sha256=_put(folder, plan), bundle_sha256=pin, sessions=screen["common"],
                warnings=sum(len(row["warnings"]) for row in screen["instruments"].values()))


def _evaluate(root, plan):
    from quantlab import multi_accounts, multi_audit, multi_weights, multi_stress

    policy = plan["policy"]
    pin = policy["screen"]["inputs"]["bundle_sha256"]
    screen, panel = _screen(root, pin)
    require(screen["state"] == "READY" and json_bytes(_policy(screen)) == json_bytes(policy)
            and plan["creator"]["dirty"] is False and set(plan) == {"creator", "policy", "frozen_utc"}
            and datetime.fromisoformat(plan["frozen_utc"]).utcoffset() == timedelta(0),
            "Changed multi-asset screen or policy")
    require(multi_weights.LOOKBACK == policy["lookback"] and multi_weights.RESERVE == D(policy["reserve_weight"])
            and multi_weights.SHRINKAGE == D(policy["diagonal_shrinkage"]), "Changed allocation assumptions")
    choices = multi_weights.decisions(panel)
    multi_audit.targets(panel, choices)
    cases = []
    for slip in policy["slippage_bp"]:
        ledgers = multi_accounts.evaluate(panel, choices, slip)
        case = multi_stress.evaluate(ledgers, slip)
        require(case["cost_bp"] == int(policy["fee_bp"]) + int(slip)
                and case["accounts"].keys() == ledgers.keys(), "Incorrect P27 case")
        for key, account in case["accounts"].items():
            multi_audit.account(ledgers[key], account)
            require(account["ledger_sha256"] == digest(json_bytes(ledgers[key]))
                    and [s["name"] for s in account["stress"]] == policy["stress"]
                    and len(account["rolling"]) == len(ledgers[key]) - policy["rolling_sessions"] + 1,
                    "Incomplete portfolio evidence")
        cases.append(case)
    return dict(screen=screen, decisions=choices, cases=cases, retrospective=True,
                research_authorized=False, prospective_approved=False)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(creator == plan["creator"], "Use the original clean revision for the run")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, identifier):
    folder = explore_variants._folder(root / "multi")
    saved = _get(folder, identifier)
    packet = _packet(root, folder, saved["plan_sha256"])
    require(digest(json_bytes(packet)) == identifier, "Multi-asset receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P27 checkout")
    if args.step == "freeze":
        return _freeze(root, folder, args, before)
    from quantlab.multi_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P27 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed multi-asset result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                bundle_sha256=packet["result"]["screen"]["inputs"]["bundle_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "multi", create=args.step == "freeze")
    shared = explore_variants._folder(root / "strategies", create=True)
    with (shared / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
    if output["state"] == "BLOCKED":
        raise SystemExit(2)
