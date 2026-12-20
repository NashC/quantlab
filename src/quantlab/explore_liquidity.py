"""Freeze and replay one P44 liquidity study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_fees, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("liquidity", help="Check bond order size and cost assumptions")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--fees-sha256" if step == "freeze" else "--sha256", required=True)
        if step == "freeze":
            item.add_argument("--quotes", type=Path, help="Private quote and optional fill CSV to retain for replay")


def _pin_quotes(folder, path):
    if path is None:
        return None
    from quantlab import explore_inputs, liquidity_quotes
    raw = explore_inputs._read(explore_inputs.private_output(path), 4 << 20)
    require(bool(liquidity_quotes.parse(raw)), "Empty quote file")
    return _put(folder, dict(schema=1, csv=raw.decode("utf8"), sha256=digest(raw)))


def _quotes(folder, key):
    if key is None:
        return {}
    from quantlab import liquidity_quotes
    data = _get(folder, key)
    raw = data["csv"].encode("utf8")
    require(data["schema"] == 1 and digest(raw) == data["sha256"], "Changed quote source")
    return liquidity_quotes.parse(raw)


def _prepare(root, key, quotes):
    folder = explore_variants._folder(root / "fees")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    source = plan["policy"]
    require(receipt["research_authorized"] is False and source == receipt["result"]["policy"]
            and source["fees"] == list(explore_fees.FEES), "Unexpected P43 scope")
    parent = _get(explore_variants._folder(root/"bond-check"), source["bond_check_sha256"])
    bands = _get(explore_variants._folder(root/"bands"), parent["result"]["policy"]["bands_sha256"])
    bundle = bands["result"]["policy"]["screens"]["bonds"]["inputs"]["bundle_sha256"]
    require(explore_variants._HASH.fullmatch(bundle), "Invalid bond bundle")
    policy = dict(schema=1, fees_sha256=key, fees_plan_sha256=receipt["plan_sha256"],
                  groups=["bonds"], bundle=bundle, quotes_sha256=quotes, order_cost_bp=5,
                  volume_sessions=20, start=2011, end=2025, retrospective=True,
                  prospective_approved=False, research_authorized=False)
    return policy, plan


def compare(panel, orders, prior, data):
    from quantlab import liquidity_audit, fee_controls, fee_execution, liquidity_crossings, liquidity_volume
    medians = liquidity_volume.build(data, panel)
    schedules = fee_controls.build(panel, orders)
    activity = {}
    for name,(targets,selected) in schedules.items():
        account, rows = fee_execution.evaluate(panel, targets, selected, 5)
        require(account == prior["accounts"][name]["5"], "Changed P43 ledger")
        summary = liquidity_volume.evaluate(rows, medians)
        liquidity_audit.volume(data, rows, summary)
        trades = prior["trades"][name]["5"]
        require(sum(x["tickets"] for x in summary.values()) == trades["tickets"], "Incomplete ticket inventory")
        activity[name] = dict(volume=summary, traded=trades["traded"], tickets=trades["tickets"],
                              ledger_sha256=account["ledger_sha256"])
        del rows
    crossings = liquidity_crossings.evaluate(panel, schedules, prior["accounts"])
    liquidity_audit.crossings(panel, schedules, crossings)
    return dict(activity=activity, crossings=crossings)


def _evaluate(root, frozen, *, capture=None):
    from quantlab import explore_inputs
    source = frozen["policy"]
    policy, plan = _prepare(root, source["fees_sha256"], source["quotes_sha256"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P44 policy")
    quotes = _quotes(explore_variants._folder(root/"liquidity"), policy["quotes_sha256"])
    inputs = {}
    prior = explore_fees._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["fees_plan_sha256"], result=prior, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["fees_sha256"], "P43 replay mismatch")
    if capture is not None:
        capture.update(inputs, bond_accounts=prior["groups"]["bonds"]["accounts"])
    data = explore_inputs.load(explore_variants._folder(root/"pins"/policy["bundle"]))
    result = compare(inputs['panel'], inputs['orders'], prior=prior["groups"]["bonds"], data=data)
    return dict(policy=policy, groups=dict(bonds=result), quotes=quotes)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "liquidity")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Liquidity receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P44 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.fees_sha256, _pin_quotes(folder, args.quotes))
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), groups=policy["groups"])
    from quantlab.liquidity_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P44 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed liquidity comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                scored=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "liquidity", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
