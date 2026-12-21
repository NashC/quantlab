"""Freeze and replay one P57 exposure attribution study."""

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
    parser = actions.add_parser("exposure-match", help="Compare momentum with exposure-matched controls")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--transfer-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    folder = explore_variants._folder(root / "momentum-transfer")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    p = plan["policy"]
    require(receipt["research_authorized"] is False and json_bytes(p) == json_bytes(receipt["result"]["policy"])
            and p["retrospective"] is True and p["research_authorized"] is False
            and p["symbols"] == ["SPY", "QQQ", "GLD", "EFA"] and p["costs_bp"] == [5, 15]
            and p["reserve"] == "BIL" and len(p["fills"]) == 108, "Unexpected P56 study")
    return dict(schema=1, transfer_sha256=key, transfer_plan_sha256=receipt["plan_sha256"],
                symbols=p["symbols"], reserve="BIL", costs_bp=[5, 15], lags=[0, 1, 5],
                fixed_entry=p["fills"][0]["fill_date"], folds=p["folds"], source_sha256=p["source_sha256"],
                controls=["monthly_80_20", "constant_target_matched_to_actual_mean_weight"],
                match_tolerance="1e-10", match_period="all_held_intervals_excluding_final_close",
                sensitivity="omit_each_calendar_year_of_realized_log_gaps_without_refitting",
                volatility="sample_daily_net_sqrt252", retrospective=True,
                research_authorized=False, prospective_approved=False)


def attribute(accounts, reports):
    """Split net log growth additively and check against the terminal wealth ratio."""
    with localcontext(Context(prec=60)):
        def gap(a, b):
            return D(reports[a]["ending_wealth_usd"]).ln() - D(reports[b]["ending_wealth_usd"]).ln()

        timing = gap("strategy", "matched")
        exposure = gap("matched", "monthly")
        years = {y: (1 + D(v)).ln() - (1 + D(reports["matched"]["years"][y])).ln()
                 for y, v in reports["strategy"]["years"].items()}
        require(abs(sum(years.values()) - timing) < D("1e-40")
                and abs(timing + exposure - gap("strategy", "monthly")) < D("1e-40"),
                "Inconsistent attribution")
        volatility = {}
        for name, rows in accounts.items():
            returns = [D(r["net_return"]) for r in rows]
            mean = sum(returns) / len(returns)
            variance = sum((r - mean)**2 for r in returns) / (len(returns)-1)
            volatility[name] = str((252*variance).sqrt())
        return dict(timing_log_gap=str(timing), exposure_log_gap=str(exposure),
                    annual_log_gap={y: str(x) for y, x in years.items()},
                    omit_year_gap={y: str(timing-x) for y, x in years.items()},
                    annual_volatility=volatility)


def _evaluate(root, frozen):
    from quantlab import exposure_cases, exposure_verify, momentum_verify, momentum_report

    source = frozen["policy"]
    policy = _prepare(root, source["transfer_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P57 policy")
    original = explore_momentum.replay(root, policy["transfer_sha256"])["result"]
    full, warnings = explore_transfer._panels(root, original["policy"])
    days = [r["date"] for r in full["BIL"] if r["date"] >= policy["fixed_entry"]]
    groups = {}
    for symbol in policy["symbols"]:
        panel = {name: full[name] for name in (symbol, "BIL")}
        targets = {day: D(w) for day, w in original["targets"][symbol].items()}
        group = groups[symbol] = {}
        for fee in map(str, policy["costs_bp"]):
            cases = group[fee] = {}
            for lag in policy["lags"]:
                orders, accounts = exposure_cases.evaluate(panel, symbol, targets, fee, lag)
                exposure_verify.verify(panel, symbol, targets, fee, lag, orders, accounts)
                with localcontext(Context(prec=50)):
                    reports = {k: momentum_report._account(symbol, rows, days) for k, rows in accounts.items()}
                momentum_verify.verify_summary(symbol, {fee: accounts}, {fee: reports})
                if lag == 0:
                    for name in ("strategy", "monthly"):
                        require(reports[name] == original["groups"][symbol][fee][name], "Changed P56 reference")
                cases[str(lag)] = dict(accounts=reports, matched_target=str(orders["matched"][days[0]]),
                                       attribution=attribute(accounts, reports))
                exposure_verify.verify_attribution(accounts, cases[str(lag)]["attribution"])
    return dict(policy=policy, groups=groups, warnings=warnings)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "exposure-match")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Exposure receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P57 checkout")
    if args.step == "freeze":
        policy = _prepare(root, args.transfer_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), symbols=policy["symbols"])
    from quantlab.exposure_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P57 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed exposure result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                groups=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "exposure-match", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
