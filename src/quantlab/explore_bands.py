"""Freeze and replay one P41 selective rebalancing study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_friction, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("bands", help="Compare selective rebalancing thresholds")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--friction-sha256" if step == "freeze" else "--sha256", required=True)


FEES = (5, 15, 30)
BANDS = (0, 5, 10, 20)


def _prepare(root, key):
    folder = explore_variants._folder(root / "friction")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    source = plan["policy"]
    groups = sorted(receipt["result"]["groups"])
    require(receipt["research_authorized"] is False and source == receipt["result"]["policy"]
            and groups == source["groups"], "Unexpected P40 scope")
    policy = dict(schema=1, friction_sha256=key, friction_plan_sha256=receipt["plan_sha256"],
                  groups=groups, screens=source["screens"], fees=list(FEES), bands=list(BANDS),
                  strategy="mix", trigger="prior_close_half_l1_gte_percent", start=2011, end=2025,
                  retrospective=True, prospective_approved=False, research_authorized=False)
    return policy, plan


def compare(panel, orders, baseline):
    from quantlab import band_orders, band_execution, band_attribution, band_audit
    from quantlab.resilience_execution import Engine
    engine = Engine(panel, universe=panel.keys())
    cases, attribution = {}, {}
    for band in BANDS:
        selected = band_orders.build(panel, orders, band)
        accounts = {}
        for fee in FEES:
            account, rows = band_execution.evaluate(panel, orders, selected, fee)
            accounts[str(fee)] = account
            if band == 0:
                require(account == baseline["mix"]["monthly"+str(fee)], "Monthly replay changed")
                quarterly = engine.ledger(orders, fee, "quarterly")
                require(digest(json_bytes(quarterly)) == baseline["mix"]["quarterly"+str(fee)]["ledger_sha256"],
                        "Quarterly replay changed")
                attribution[str(fee)] = band_attribution.evaluate(rows, quarterly)
                band_audit.timing(rows, quarterly, attribution[str(fee)])
                del quarterly
            del rows
        band_audit.verify(panel, orders, band, selected, accounts)
        cases[str(band)] = dict(fills=sorted(selected), accounts=accounts)
    return dict(cases=cases, attribution=attribution,
                controls={name:baseline[name] for name in ("mix", "fixed")})


def _evaluate(root, frozen, *, capture=None):
    policy, plan = _prepare(root, frozen["policy"]["friction_sha256"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P41 policy")
    inputs = {}
    prior = explore_friction._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["friction_plan_sha256"], result=prior, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["friction_sha256"], "P40 replay mismatch")
    if capture is not None:
        capture.update(inputs)
    groups = {k:compare(inputs[k]["panel"], inputs[k]["orders"], prior["groups"][k]["accounts"])
              for k in policy["groups"]}
    return dict(policy=policy, groups=groups)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "bands")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Band receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P41 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.friction_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), groups=policy["groups"])
    from quantlab.band_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P41 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed band comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                scored=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "bands", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
