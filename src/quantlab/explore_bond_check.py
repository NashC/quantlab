"""Freeze and replay one P42 bond sensitivity study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_bands, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("bond-check", help="Check bond threshold sensitivity")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--bands-sha256" if step == "freeze" else "--sha256", required=True)


FEES = (5, 15, 30)
FUNDS = tuple(sorted("AGG TLT LQD TIP HYG MBB SHY BIV BSV".split()))


def _prepare(root, key):
    folder = explore_variants._folder(root / "bands")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    source = plan["policy"]
    require(receipt["research_authorized"] is False and source == receipt["result"]["policy"]
            and "bonds" in receipt["result"]["groups"] and source["screens"]["bonds"]["state"] == "READY",
            "Missing P41 bond basket")
    policy = dict(schema=1, bands_sha256=key, bands_plan_sha256=receipt["plan_sha256"],
                  groups=["bonds"], fees=list(FEES), funds=list(FUNDS), bands=[0,20],
                  regime="prior_63_sessions_TLT_above_BIL", start=2011, end=2025,
                  retrospective=True, prospective_approved=False, research_authorized=False)
    return policy, plan


def compare(panel, orders, *, prior=None):
    from quantlab import band_orders, band_execution, band_audit, bond_periods, bond_regimes, friction_gaps
    reduced = prior is None
    decisions = {b:band_orders.build(panel, orders, b, omission=reduced) for b in (0,20)}
    accounts = {b:{} for b in decisions}
    result = {}
    for fee in FEES:
        key = str(fee)
        rows = {}
        for b, selected in decisions.items():
            account, rows[b] = band_execution.evaluate(panel, orders, selected, fee, omission=reduced)
            accounts[b][key] = account
            if not reduced:
                original = prior["cases"][str(b)]
                require(original["accounts"][key] == account and original["fills"] == sorted(selected),
                        "P41 control mismatch")
        monthly, selective = accounts[0][key], accounts[20][key]
        result[key] = dict(monthly=monthly, selective=selective,
                           gap=friction_gaps._compare(monthly, selective))
        if not reduced:
            result[key].update(years=bond_periods.evaluate(rows[0], rows[20]),
                               regimes=bond_regimes.evaluate(panel, rows[0], rows[20]))
            from quantlab import bond_audit
            bond_audit.verify(panel, rows[0], rows[20], result[key])
        del rows
    for band in decisions:
        band_audit.verify(panel, orders, band, decisions[band], accounts[band])
    return dict(fills=sorted(decisions[20]), fees=result)


def _evaluate(root, frozen, *, capture=None):
    from quantlab import bond_omit
    policy, plan = _prepare(root, frozen["policy"]["bands_sha256"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P42 policy")
    inputs = {}
    prior = explore_bands._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["bands_plan_sha256"], result=prior, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["bands_sha256"], "P41 replay mismatch")
    data = inputs["bonds"]
    panel = data["panel"]
    require(set(panel) == {*FUNDS, "BIL"}, "Changed bond universe")
    if capture is not None:
        capture.update(panel=panel, orders=data["orders"], original=inputs["original"],
                       original_cases=prior["groups"]["original"]["cases"])
    full = compare(panel, data["orders"], prior=prior["groups"]["bonds"])
    omissions = {}
    for ticker in FUNDS:
        orders = bond_omit.build(data["signals"], ticker)
        omissions[ticker] = compare({k:v for k,v in panel.items() if k != ticker}, orders)
    return dict(policy=policy, groups=dict(bonds=dict(full=full, omissions=omissions)))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "bond-check")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Bond sensitivity receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P42 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.bands_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), groups=policy["groups"])
    from quantlab.bond_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P42 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed bond comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                scored=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "bond-check", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
