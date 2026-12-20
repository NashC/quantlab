"""Freeze and replay one P46 offline quote pilot study."""

import base64
import fcntl
from decimal import Decimal
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_inputs, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("quote-pilot", help="Rehearse the two-date SIP quote pilot offline")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--quote-plan-sha256" if step == "freeze" else "--sha256", required=True)
        if step == "run":
            item.add_argument("--pages", type=Path, help="Private licensed response JSON to retain for replay")


def _source(root, key):
    from quantlab import pilot_requests, quote_audit, pilot_audit
    folder = explore_variants._folder(root / "quote-plan")
    packet = _get(folder, key)
    parent = _get(folder, packet["plan_sha256"])
    result = packet["result"]
    p = result["policy"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"] is False
            and p == parent["policy"] and p["retrospective"] is True and p["order_cost_bp"] == 5
            and p["window_seconds"] == 60 and (p["start"], p["end"]) == (2011, 2025),
            "Unexpected P45 policy")
    targets = result["targets"]
    pilot_audit.calendar(targets)
    quote_audit.verify(targets, result["coverage"], check_source=False)
    queries = pilot_requests.build(targets)
    policy = dict(schema=1, quote_plan_sha256=key, queries=queries, conditions=["R"],
                  retrospective=True, research_authorized=False, prospective_approved=False)
    return policy, result


def _unique(pairs):
    require(len(pairs) == len(dict(pairs)), "Duplicate keys in pilot pages")
    return dict(pairs)


def _invalid(_):
    raise ValueError("Invalid pilot JSON number")


def compare(policy, source, raw):
    from quantlab import pilot_pages, pilot_selection, pilot_exposure, pilot_audit
    pages = None
    if raw is not None:
        require(len(raw) <= 32 << 20, "Pilot pages exceed 32 MiB")
        pages = json.loads(raw.decode("utf8"), object_pairs_hook=_unique, parse_float=Decimal,
                           parse_constant=_invalid)
        require(isinstance(pages, dict) and pages.keys() == {q["asof"] for q in policy["queries"]},
                "Expected both pilot sessions")
    rows = []
    for query in policy["queries"]:
        day = query["asof"]
        events = pilot_pages.parse(query, pages[day]) if pages is not None else None
        for t in source["targets"]:
            if t["session"] == day:
                symbol = t["symbol"]
                obs = (pilot_selection.select(events[symbol], t["close_utc"])
                       if events is not None else dict(state="UNQUERIED"))
                rows.append(dict(symbol=symbol, session=day, **obs))
    require(len(rows) == 54, "Incomplete pilot scope")
    stats = pilot_exposure.evaluate(source["targets"], source["coverage"], rows)
    pilot_audit.verify(source["targets"], rows, stats)
    return dict(policy=policy, observations=rows, portfolios=stats)


def _packet(root, folder, key, evidence, creator=None):
    plan = _get(folder, key)
    policy, source = _source(root, plan["policy"]["quote_plan_sha256"])
    require(set(plan) == {"creator", "policy", "frozen_utc"} and plan["creator"]["dirty"] is False and (creator is None or creator == plan["creator"])
            and datetime.fromisoformat(plan["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(plan["policy"]) == json_bytes(policy), "Changed P46 plan")
    raw = None
    if evidence is not None:
        sample = _get(folder, evidence)
        raw = base64.b64decode(sample["pages"], validate=True)
        require(digest(raw) == sample["sha256"], "Different pilot pages")
    return dict(schema=1, research_authorized=False, plan_sha256=key, pages_sha256=evidence,
                result=compare(policy, source, raw))


def replay(root, key):
    folder = explore_variants._folder(root / "quote-pilot")
    saved = _get(folder, key)
    packet = _packet(root, folder, saved["plan_sha256"], saved["pages_sha256"])
    require(digest(json_bytes(packet)) == key, "P46 replay mismatch")
    return packet


def process(root, folder, args):
    from quantlab.quote_pilot_report import render
    before = _provenance()
    require(not before["dirty"], "Use a clean P46 checkout")
    if args.step == "freeze":
        policy, _ = _source(root, args.quote_plan_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), queries=policy["queries"])
    checking = args.step == "replay"
    if checking:
        packet = replay(root, args.sha256)
    else:
        evidence = None
        if args.pages is not None:
            raw = explore_inputs._read(explore_inputs.private_output(args.pages), 32 << 20)
            plan = _get(folder, args.sha256)
            policy, source = _source(root, plan["policy"]["quote_plan_sha256"])
            require(plan["creator"] == before and policy == plan["policy"], "Changed P46 plan")
            compare(policy, source, raw)
            evidence = _put(folder, dict(sha256=digest(raw), pages=base64.b64encode(raw).decode()))
        packet = _packet(root, folder, args.sha256, evidence, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Checkout changed during P46")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed P46 result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                pages_supplied=packet["pages_sha256"] is not None)


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "quote-pilot", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
