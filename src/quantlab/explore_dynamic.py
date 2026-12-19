"""Freeze and replay one P30 comparison without touching the archived trend study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import dynamic_walk as walk, equity_mix, explore_multi, explore_studio, explore_variants
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("dynamic", help="Compare fixed monthly rules against P29 controls")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--history-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    folder = explore_variants._folder(root / "history")
    receipt = _get(folder, key)
    prior = _get(folder, receipt["plan_sha256"])["policy"]
    body = receipt["result"]
    screen = body["screen"]
    equity_mix.verify(body["targets"])
    require(receipt["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and screen["state"] == "READY"
            and screen == prior["screen"] and prior["targets"] == body["targets"]
            and body["targets"] == equity_mix.targets() and prior["fee_bp"] == "5"
            and prior["slippage_bp"] == ["0", "10"] and prior["starting_cash_usd"] == "10000"
            and [c["cost_bp"] for c in body["cases"]] == [5, 15]
            and all(c["accounts"].keys() == body["targets"].keys() for c in body["cases"]), "Invalid P29 source")

    days = walk.sessions()
    bundle = screen["inputs"]["bundle_sha256"]
    warm, signals = explore_multi._screen(root, bundle, days=days)
    require(warm["inputs"] == screen["inputs"], "Changed archive")
    policy = dict(schema=1, history_sha256=key, history_plan_sha256=receipt["plan_sha256"],
                  question="How did three fixed rules change growth, drawdown, turnover and market exposure?",
                  signal_screen=warm, score_screen=screen, slots=walk.schedule(days), controls=walk.controls(),
                  start="2008-01-02", through="2025-12-31", timing="month_end_signal_next_session_close",
                  variants={rule: dict(primary=values[0], sensitivity=values[1]) for rule, values in walk.RULES.items()},
                  trend="SPY positive total return 80%, otherwise zero",
                  volatility="10% / annualized SPY sample volatility (252), cap 80%, cap if zero",
                  relative="top four non-BIL returns, 12 decimals half even, alphabetical ties, 20% each",
                  residual="BIL", starting_cash_usd="10000", fee_bp="5", slippage_bp=["0", "10"],
                  terminal_sale=False, price_basis="ex_date_reinvestment", folds="continuous_calendar_years",
                  retrospective=True, prospective_approved=False, research_authorized=False)
    return policy, signals, body["cases"]


def _evaluate(root, frozen):
    key = frozen["policy"]["history_sha256"]
    policy, signals, controls = _prepare(root, key)
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and policy["signal_screen"]["state"] == "READY"
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P30 policy or coverage")
    # Keep P29's unit baseline for pricing. Earlier observations inform decisions only.
    expected = policy["score_screen"]
    screen, panel = explore_multi._screen(root, expected["inputs"]["bundle_sha256"],
                                         days=walk.history_accounts.sessions())
    require(json_bytes(screen) == json_bytes(expected), "P29 scoring inputs changed")
    decisions = walk.decisions(signals, walk.sessions(), policy["slots"])
    cases = [walk.evaluate(panel, decisions, slip, control)
             for slip, control in zip(policy["slippage_bp"], controls, strict=True)]
    return dict(history_sha256=key, signal_screen=policy["signal_screen"], score_screen=screen,
                decisions=decisions, cases=cases, retrospective=True, research_authorized=False,
                prospective_approved=False)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "dynamic")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Dynamic receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P30 checkout")
    if args.step == "freeze":
        policy, _, _ = _prepare(root, args.history_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        screen = policy["signal_screen"]
        if screen["state"] != "READY":
            return dict(state="BLOCKED", screen_sha256=_put(folder, screen),
                        blocked=[s for s, row in screen["instruments"].items() if row["blockers"]])
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), decisions=len(policy["slots"]),
                    history_sha256=args.history_sha256)
    from quantlab.dynamic_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P30 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed dynamic comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                history_sha256=packet["result"]["history_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "dynamic", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
