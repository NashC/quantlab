"""Freeze and replay one configurable ETF study."""

import fcntl
import json
from datetime import datetime, timedelta
from decimal import Context, Decimal as D, localcontext
from pathlib import Path

from quantlab import explore_momentum, explore_transfer, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("studio-rule", help="Configure a historical ETF comparison")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        if step == 'freeze':
            item.add_argument('--spec', type=Path, required=True)
        item.add_argument("--transfer-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key, spec):
    from quantlab import studio_rules
    settings = studio_rules.validate(spec)
    parent = _get(explore_variants._folder(root / "momentum-transfer"), key)
    p = parent["result"]["policy"]
    require(parent["research_authorized"] is False and p["retrospective"] is True
            and settings["symbol"] in p["symbols"] and p["reserve"] == settings["reserve"]
            and len(p["fills"]) == 108, "Expected the frozen P56 source")
    return dict(schema=1, transfer_sha256=key, spec=settings, starting_cash_usd="10000",
                entry=p["fills"][0]["fill_date"], through=p["folds"][-1]["last"],
                controls=["hold", "monthly"], retrospective=True, research_authorized=False)


def _evaluate(root, frozen):
    from quantlab import studio_rules, momentum_report, momentum_verify

    policy = frozen["policy"]
    from quantlab import rotation_rules, rotation_report
    rotation = policy.get("schema") in (3, 4)
    spec = (rotation_rules if rotation else studio_rules).validate(policy["spec"])
    if not rotation:
        symbol, fee = spec["symbol"], str(spec["fee_bp"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0), "Invalid freeze")
    original = None
    if rotation or policy.get("schema") == 2:
        key = policy["bundle_sha256"]
        require(explore_variants._HASH.fullmatch(key), "Invalid input pin")
        pin = explore_variants._folder(root / "pins" / key)
        rebuilt, report, panel = _checked(pin, spec, policy["handoff_sha256"], policy["schema"] == 4)
        require(rebuilt and json_bytes(rebuilt) == json_bytes(policy), "Changed dataset qualification")
        warnings = list(report["limitations"])
        for code, item in sorted(report["instruments"].items()):
            warnings.extend(f"{code} · {w}" for w in item["warnings"])
    else:
        key = policy["transfer_sha256"]
        require(json_bytes(policy) == json_bytes(_prepare(root, key, spec)), "Changed strategy settings")
        original = explore_momentum.replay(root, key)["result"]
        full, warnings = explore_transfer._panels(root, original["policy"])
        panel = {s: full[s] for s in (symbol, spec["reserve"])}
    if policy["schema"] == 4:
        from quantlab import rotation_batch
        base = dict(policy, schema=3)
        variants = base.pop("variants")
        cases = [rotation_report.evaluate(dict(base, spec=v), panel, warnings) for v in variants]
        return dict(policy=policy, cases=cases, sensitivity=rotation_batch.summarize(cases))
    if rotation:
        return rotation_report.evaluate(policy, panel, warnings)
    orders, accounts = studio_rules.evaluate(panel, spec)
    days = [r["date"] for r in panel[symbol] if r["date"] >= policy["entry"]]
    with localcontext(Context(prec=50)):
        summary = {k: momentum_report._account(symbol, rows, days) for k, rows in accounts.items()}
    momentum_verify.verify_summary(symbol, {fee: accounts}, {fee: summary})
    reference = original is not None and spec["signal"] == "momentum" and spec["cap_pct"] == 80 and spec["lookback"] == 252 and fee in ("5", "15")
    if reference:
        require(summary == original["groups"][symbol][fee], "Different P56 control")
    return dict(policy=policy, accounts=summary, warnings=warnings, reproduced_p56=reference,
                targets={d:str(w) for d,w in orders.items()})


def render(packet):
    from html import escape
    from quantlab.forecast_report import _table
    result = packet["result"]
    if result["policy"]["schema"] == 4:
        from quantlab import rotation_batch
        return rotation_batch.render(packet)
    if result["policy"]["schema"] == 3:
        from quantlab import rotation_report
        return rotation_report.render(packet)
    s = result["policy"]["spec"]
    rows = []
    name = {"trend":"Moving average", "volatility":"Volatility target", "momentum":"Momentum"}[s["signal"]]
    rule = f"""target {s['cap_pct']}% in the ETF when its prior
    {s['lookback']}-session return is positive and zero otherwise."""
    if s["signal"] == "trend":
        rule = f"target {s['cap_pct']}% when the total return index exceeds its {s['lookback']}-session mean and zero otherwise."
    elif s["signal"] == "volatility":
        rule = (f"divide the {s['target_pct']}% target by annualized volatility over {s['lookback']} returns. "
                f"Cap exposure at {s['cap_pct']}% and use the cap for zero volatility.")
    for key, label in (("strategy",name), ("benchmark","Hold"), ("monthly","Monthly reset")):
        r = result["accounts"][key]
        rows.append((label, *(f"{D(r[k]):.2%}" for k in ("cagr","max_drawdown","mean_weight")),
                     f'{D(r["cost_usd"]):,.2f}', f'{D(r["ending_wealth_usd"]):,.2f}'))
    table = _table("Net results", ["Rule","CAGR","Max loss","Mean ETF","Costs USD","Final USD"], rows)
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>Strategy comparison</title><style>{css}code{{overflow-wrap:anywhere}}</style>
    <main><p>QuantLab · Exploratory · 2017–2025</p><h1>{escape(s['symbol'])} and BIL</h1>
    <p>At the next close after month end, {rule} BIL holds the rest.
    Both controls start at the cap. Hold drifts and Monthly resets to the cap.</p>
    <p>$10,000 initial value · {s['fee_bp']} bp per dollar traded including entry · No terminal sale</p>
    {table}<h2>Historical data limitations</h2>
    {''.join('<p>'+escape(w)+'</p>' for w in result['warnings'])}
    <p>Plan <code>{packet['plan_sha256']}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></html>"""


def _checked(pin, spec, handoff, batch=False):
    from quantlab.studio_qualification import qualify

    report, panel = qualify(pin, spec, handoff)
    if report["state"] != "READY":
        return None, report, {}
    require(report["bundle_sha256"] == pin.name, "Incorrect input pin")
    policy = dict(schema=2, spec=spec, bundle_sha256=pin.name, handoff_sha256=handoff,
                  entry="2017-01-03", through="2025-12-31", starting_cash_usd="10000",
                  controls=["hold", "monthly"], retrospective=True, research_authorized=False,
                  qualification_sha256=digest(json_bytes(report)))
    if "symbols" in spec:
        from quantlab import rotation_dates
        policy.update(schema=3, controls=["equal_hold", "equal_reset"], entry=rotation_dates.entry(spec),
                      through=report["common_sessions"][-1])
        if batch:
            from quantlab import rotation_batch
            policy.update(schema=4, variants=rotation_batch.expand(spec))
    return policy, report, panel


def portfolio_policy(studio, spec, batch=False):
    from quantlab import explore_inputs
    root = studio.root
    symbols = spec["symbols"] if "symbols" in spec else [spec["symbol"]]
    source = studio.source
    pins = explore_variants._folder(root / "pins", create=True)
    handoff = source.get("handoff_sha256")
    if "bundle" in source:
        pin = explore_variants._retain(pins, source["bundle"], handoff)
    else:
        pin = explore_inputs.pin(source["database"], source["quality"], pins,
                                 addresses=sorted(["US:" + s for s in symbols] + ["US:BIL"]))
    policy, report, _ = _checked(pin, spec, handoff, batch)
    return policy, report


def browser(studio, request):
    from quantlab import studio_rules

    request = request.copy()
    batch = request.pop("batch", False)
    action = request["action"]
    require(type(batch) is bool and not (batch and action == "replay"), "Invalid batch request")
    require(action in ("check", "run", "replay") and set(request) == (
        {"action", "sha256"} if action == "replay" else
        {"action", "spec", "preflight_sha256"} if action == "run" else {"action", "spec"}),
        "Unexpected strategy request")
    before = _provenance()
    require(before == studio.startup_provenance, "Restart the studio after code changes")
    root = studio.root
    if action == "replay":
        packet = replay(root, request["sha256"])
    else:
        from quantlab import rotation_rules
        require(isinstance(request["spec"], dict), "Invalid settings")
        rotation = "symbols" in request["spec"]
        require(not batch or rotation, "Batch requires a rotation")
        spec = (rotation_rules if rotation else studio_rules).validate(request["spec"])
        symbols = spec["symbols"] if rotation else [spec["symbol"]]
        policy, report = portfolio_policy(studio, spec, batch)
        if policy is None:
            return dict(state="BLOCKED", message=" ".join(report["blockers"]) or "Incomplete history")
        check = digest(json_bytes(policy))
        if action == "check":
            return dict(state="READY", preflight_sha256=check,
                        message=f"{', '.join(symbols)} and BIL verified across {len(report['common_sessions'])} sessions including warm-up.")
        require(check == request["preflight_sha256"], "Settings or inputs changed. Check dataset again.")
        require(not before["dirty"], "Use a clean checkout to freeze results")
        folder = explore_variants._folder(root / "studio-rule", create=True)
        frozen = dict(policy=policy, creator=before, frozen_utc=now().isoformat())
        packet = _packet(root, folder, _put(folder, frozen), before)
    html = render(packet)
    require(_provenance() == before, "Checkout changed during execution")
    key = digest(json_bytes(packet))
    if action == "run":
        require(_put(folder, packet) == key, "Changed result")
        _replace(folder / (key + ".html"), html.encode())
    return dict(state="REPLAY_VERIFIED" if action == "replay" else "EXPLORATORY",
                message="Verified comparison. Save the result ID for replay.", sha256=key,
                portfolio_analysis=packet["result"]["policy"]["schema"] == 3,
                report_sha256=digest(html.encode()), html=html)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "studio-rule")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Strategy receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean studio checkout")
    if args.step == "freeze":
        from quantlab.history_sources import _unique
        require(args.spec.is_file() and args.spec.stat().st_size <= 4096, "Expected a small settings file")
        settings = json.loads(args.spec.read_text(), object_pairs_hook=_unique)
        policy = _prepare(root, args.transfer_sha256, settings)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), spec=policy["spec"])
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during studio verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed strategy result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                reproduced_p56=packet["result"].get("reproduced_p56", False))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "studio-rule", create=args.step == "freeze")
    with (folder / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
