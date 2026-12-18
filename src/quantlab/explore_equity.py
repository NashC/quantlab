"""P28 fixed equity budgets on the original P27 screen and closing calendar."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_multi, explore_studio, explore_variants
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance

CONTROLS = {"equal": "equal", "spy_80": "benchmark", "passive": "passive"}


def arguments(actions):
    parser = actions.add_parser("equity", help="Compare equity budgets on the pinned P27 universe")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        if step == "freeze":
            item.add_argument("--multi-sha256", required=True, help="P27 result digest")
        else:
            item.add_argument("--sha256", required=True, help="Plan digest" if step == "run" else "Result digest")


def _policy(root, pin):
    from quantlab import equity_mix

    folder = explore_variants._folder(root / "multi")
    receipt = _get(folder, pin)
    plan = _get(folder, receipt["plan_sha256"])
    body = receipt["result"]
    screen = body["screen"]
    require(receipt.get("schema") == 1 and plan["creator"]["dirty"] is False
            and screen["research_authorized"] is False
            and receipt["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and screen["state"] == "READY"
            and set(screen["instruments"]) == set(explore_multi.UNIVERSE)
            and json_bytes(plan["policy"]) == json_bytes(explore_multi._policy(screen))
            and [case["cost_bp"] for case in body["cases"]] == [5, 15]
            and all(set(case["accounts"]) == {"equal", "inverse", "parity", "benchmark", "passive"}
                    and all({"ledger_sha256", "ending_wealth_usd", "max_drawdown", "stress", "rolling"} <= set(a)
                            for a in case["accounts"].values()) for case in body["cases"]), "Invalid P27 source")
    targets = equity_mix.targets()
    equity_mix.verify(targets)
    return dict(schema=1, multi_sha256=pin, multi_plan_sha256=receipt["plan_sha256"],
                bundle_sha256=screen["inputs"]["bundle_sha256"], targets=targets,
                question="How did increasing equity change wealth, drawdown and participation versus monthly SPY/BIL?",
                start="2020-01-02", through="2025-12-31", controls=CONTROLS,
                starting_cash_usd="10000", frequency="first_monthly_close_except_passive", terminal_sale=False,
                fee_bp="5", slippage_bp=["0", "10"], capture="sum_monthly_returns_by_spy_80_sign",
                sign_tolerance="1e-40", retrospective=True, research_authorized=False, prospective_approved=False)


def _replicate(case, source):
    require(case["cost_bp"] == source["cost_bp"], "P27 cost mismatch")
    for key, prior in CONTROLS.items():
        old = source["accounts"][prior]
        current = case["accounts"][key]
        require(json_bytes({field: current[field] for field in old}) == json_bytes(old),
                f"Control differs from P27 for {key}")


def _evaluate(root, frozen):
    from quantlab import equity_accounts, equity_capture

    policy = frozen["policy"]
    pin = policy["multi_sha256"]
    require(set(frozen) == {"creator", "policy", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(_policy(root, pin)), "Changed equity protocol")
    original = explore_multi.replay(root, pin)
    require(digest(json_bytes(original)) == pin, "P27 result changed")
    screen, panel = explore_multi._screen(root, policy["bundle_sha256"])
    require(json_bytes(screen) == json_bytes(original["result"]["screen"]), "P27 screen changed")
    cases = []
    for slip, source in zip(policy["slippage_bp"], original["result"]["cases"], strict=True):
        ledgers = equity_accounts.evaluate(panel, policy["targets"], slip)
        case = equity_capture.evaluate(ledgers, slip)
        equity_capture.audit(case, ledgers)
        _replicate(case, source)
        require(case["accounts"].keys() == ledgers.keys() == policy["targets"].keys()
                and case["up_months"] + case["down_months"] + case["flat_months"] == 72
                and all(digest(json_bytes(rows)) == case["accounts"][k]["ledger_sha256"]
                        for k, rows in ledgers.items()), "Incomplete P28 evidence")
        cases.append(case)
    return dict(multi_sha256=pin, screen=screen, targets=policy["targets"], cases=cases,
                retrospective=True, research_authorized=False, prospective_approved=False)


def _packet(root, folder, key, creator=None):
    frozen = _get(folder, key)
    if creator is not None:
        require(creator == frozen["creator"], "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, frozen), research_authorized=False)


def replay(root, identifier):
    folder = explore_variants._folder(root / "equity")
    saved = _get(folder, identifier)
    packet = _packet(root, folder, saved["plan_sha256"])
    require(digest(json_bytes(packet)) == identifier, "Equity receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P28 checkout")
    if args.step == "freeze":
        frozen = dict(creator=before, frozen_utc=now().isoformat(), policy=_policy(root, args.multi_sha256))
        require(_provenance() == before, "Code changed during freeze")
        return dict(state="FROZEN", sha256=_put(folder, frozen), multi_sha256=args.multi_sha256)
    from quantlab.equity_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P28 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed equity result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                multi_sha256=packet["result"]["multi_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "equity", create=args.step == "freeze")
    shared = explore_variants._folder(root / "strategies")
    with (shared / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
