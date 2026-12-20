"""Freeze and replay one P45 quote coverage study."""

import csv
import fcntl
from io import StringIO
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_liquidity, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("quote-plan", help="Plan quote requests and assess pre-close coverage")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--liquidity-sha256" if step == "freeze" else "--sha256", required=True)
        if step == "freeze":
            item.add_argument("--quotes", type=Path, help="Private quote and optional fill CSV to retain for replay")


def _pin_quotes(folder, path):
    if path is None:
        return None
    from quantlab import explore_inputs, liquidity_quotes, quote_coverage
    raw = explore_inputs._read(explore_inputs.private_output(path), 4 << 20)
    require(bool(liquidity_quotes.parse(raw, symbols=quote_coverage.SYMBOLS)), "Empty quote file")
    return _put(folder, dict(schema=1, csv=raw.decode("utf8"), sha256=digest(raw)))


def _quotes(folder, key):
    if key is None:
        return None
    data = _get(folder, key)
    raw = data["csv"].encode("utf8")
    require(data["schema"] == 1 and digest(raw) == data["sha256"], "Changed quote source")
    return raw


def _prepare(root, key, quotes):
    folder = explore_variants._folder(root / "liquidity")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    require(receipt["research_authorized"] is False and plan["policy"] == receipt["result"]["policy"],
            "Unexpected P44 receipt")
    policy = dict(schema=1, liquidity_sha256=key, liquidity_plan_sha256=receipt["plan_sha256"],
                  groups=["bonds", "original"], quotes_sha256=quotes, order_cost_bp=5,
                  window_seconds=60, start=2011, end=2025, retrospective=True,
                  prospective_approved=False, research_authorized=False)
    return policy, plan


def export(targets):
    stream = StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["symbol", "session", "close_utc"])
    for row in targets:
        writer.writerow([row["symbol"], row["session"], row["close_utc"]])
    return stream.getvalue().encode()


def compare(inputs, activity, raw):
    from quantlab import band_orders, band_execution, fee_controls, fee_execution, quote_targets, quote_coverage
    from quantlab import quote_audit
    lookup = {}

    def collect(name, account, rows, expected):
        require(account == expected, "Changed portfolio ledger")
        requests = quote_targets.build({name: rows})
        quote_audit.holdings(name, rows, requests)
        for target in requests:
            key = target["symbol"], target["session"]
            if key in lookup:
                existing = lookup[key]
                require(existing["close_utc"] == target["close_utc"] and name not in existing["orders"],
                        "Inconsistent quote lookup")
                existing["orders"].update(target["orders"])
            else:
                lookup[key] = target

    panel = inputs["panel"]
    for name, (schedule, selected) in fee_controls.build(panel, inputs["orders"]).items():
        collect(name, *fee_execution.evaluate(panel, schedule, selected, 5), inputs["bond_accounts"][name]["5"])
    original = inputs["original"]
    panel, orders = original["panel"], original["orders"]
    for band, name in ((0, "global_monthly"), (20, "global_selective")):
        selected = band_orders.build(panel, orders, band)
        case = inputs["original_cases"][str(band)]
        require(sorted(selected) == case["fills"], "Changed original trades")
        collect(name, *band_execution.evaluate(panel, orders, selected, 5), case["accounts"]["5"])
    targets = [lookup[k] for k in sorted(lookup)]
    matches = {}
    coverage = quote_coverage.evaluate(targets, raw, matches=matches)
    for row in targets:
        row["quote_utc"] = matches.get((row["symbol"], row["session"]))
    quote_audit.verify(targets, coverage, raw)
    for name, prior in activity.items():
        require(coverage[name]["tickets"] == prior["tickets"], "Changed P44 ticket count")
    return dict(targets=targets, coverage=coverage)


def _evaluate(root, frozen, *, capture=None):
    source = frozen["policy"]
    policy, plan = _prepare(root, source["liquidity_sha256"], source["quotes_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P45 policy")
    raw = _quotes(explore_variants._folder(root/"quote-plan"), policy["quotes_sha256"])
    inputs = {}
    prior = explore_liquidity._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["liquidity_plan_sha256"], result=prior, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["liquidity_sha256"], "P44 replay mismatch")
    if capture is not None:
        capture.update(inputs)
    return dict(policy=policy, **compare(inputs, prior["groups"]["bonds"]["activity"], raw))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "quote-plan")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Quote plan receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P45 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.liquidity_sha256, _pin_quotes(folder, args.quotes))
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), groups=policy["groups"])
    from quantlab.quote_plan_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P45 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed quote plan")
    page = folder / (identifier + ".html")
    _replace(page, html)
    data = export(packet["result"]["targets"])
    path = folder / (digest(data) + ".csv")
    _replace(path, data)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                quote_plan=str(path), quote_plan_sha256=digest(data), targets=len(packet["result"]["targets"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "quote-plan", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
