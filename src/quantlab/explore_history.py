"""P29. Extend the fixed P28 mandates to the 2008–2025 joint calendar."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import equity_mix, explore_equity, explore_multi, explore_studio, explore_variants
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("history", help="Extend P28 to 2008 using the same twelve funds")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--equity-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    from quantlab import history_accounts

    folder = explore_variants._folder(root / "equity")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    body = receipt["result"]
    parent = explore_equity._policy(root, body["multi_sha256"])
    require(json_bytes(plan["policy"]) == json_bytes(parent)
            and receipt["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and body["targets"] == parent["targets"]
            and body["screen"]["inputs"]["bundle_sha256"] == parent["bundle_sha256"]
            and [c["cost_bp"] for c in body["cases"]] == [5, 15]
            and all(c["accounts"].keys() == body["targets"].keys() for c in body["cases"]), "Invalid P28 source")
    equity_mix.verify(body["targets"])
    days = history_accounts.sessions()
    screen, panel = explore_multi._screen(root, parent["bundle_sha256"], days=days)
    require(screen["inputs"] == body["screen"]["inputs"] and len(days) == 4529
            and (days[0], days[-1]) == ("2008-01-02", "2025-12-31"), "Changed P29 inputs")
    policy = dict(schema=1, equity_sha256=key, equity_plan_sha256=receipt["plan_sha256"],
                  question="Did the matched equity comparisons persist in the earlier period and over the full history?",
                  screen=screen, targets=body["targets"], starting_cash_usd="10000",
                  frequency="first_monthly_close_except_passive", terminal_sale=False, fee_bp="5",
                  slippage_bp=["0", "10"], periods=["2008–2019", "2020–2025", *map(str, range(2008, 2026))],
                  carry_holdings=True, stress=["2008", "2020 Q1", "2022", "2025 Q2"], rolling_sessions=252,
                  capture=parent["capture"], sign_tolerance=parent["sign_tolerance"],
                  retrospective=True, research_authorized=False, prospective_approved=False)
    return policy, panel, days


def _evaluate(root, frozen):
    from quantlab import history_accounts, history_metrics, history_periods

    key = frozen["policy"]["equity_sha256"]
    policy, panel, days = _prepare(root, key)
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and policy["screen"]["state"] == "READY" and json_bytes(policy) == json_bytes(frozen["policy"]),
            "Changed P29 inputs or policy")
    require(digest(json_bytes(explore_equity.replay(root, key))) == key, "P28 result changed")
    cases = []
    for slip in policy["slippage_bp"]:
        ledgers = history_accounts.evaluate(panel, policy["targets"], slip, days)
        case = history_metrics.evaluate(ledgers, slip, days)
        periods = history_periods.evaluate(ledgers, days)
        require(case["cost_bp"] == 5 + int(slip) and case["accounts"].keys() == policy["targets"].keys()
                == ledgers.keys() == periods.keys()
                and sum(case[k + "_months"] for k in ("up", "down", "flat")) == 216, "Incomplete P29 case")
        for name, account in case["accounts"].items():
            require(account["ledger_sha256"] == digest(json_bytes(ledgers[name]))
                    and [p["name"] for p in periods[name]] == policy["periods"]
                    and [p["name"] for p in account["stress"]] == policy["stress"], "Incomplete P29 account")
            history_periods.audit_summary(account, periods[name])
            account["periods"] = periods[name]
        cases.append(case)
        del ledgers
    return dict(equity_sha256=key, screen=policy["screen"], targets=policy["targets"], cases=cases,
                retrospective=True, research_authorized=False, prospective_approved=False)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "history")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Historical comparison differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P29 checkout")
    if args.step == "freeze":
        policy, _, days = _prepare(root, args.equity_sha256)
        require(_provenance() == before, "Checkout changed during the screen")
        screen = policy["screen"]
        if screen["state"] != "READY":
            return dict(state="BLOCKED", screen_sha256=_put(folder, screen),
                        blocked=[s for s, row in screen["instruments"].items() if row["blockers"]])
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), sessions=len(days), equity_sha256=args.equity_sha256)

    from quantlab.history_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P29 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed P29 result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                equity_sha256=packet["result"]["equity_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "history", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
