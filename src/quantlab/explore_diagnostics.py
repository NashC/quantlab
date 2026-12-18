"""P23 post hoc diagnostics on the exact P22 forecasts and executions."""

import fcntl
import json
from datetime import datetime, timedelta
from decimal import Context, Decimal as D, localcontext
from pathlib import Path

from quantlab import explore_forecast, explore_studio, explore_variants, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("diagnostics", help="Explain the paired P22 result on its original trades")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        command = steps.add_parser(step)
        command.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT, help="Private P22 library")
        if step == "freeze":
            command.add_argument("--forecast-sha256", required=True, help="P22 comparison result digest")
        else:
            command.add_argument("--sha256", required=True, help="P23 plan digest" if step == "run" else "P23 result digest")


def _policy(pin, packet, *, schema=2):
    from quantlab.diagnostic_concentration import LOG_TIE
    from quantlab import diagnostic_uncertainty as bootstrap

    body = packet["result"]
    require(packet["research_authorized"] is False and body["research_authorized"] is False
            and body["retrospective"] is True and len(body["accounts"]) == 6
            and len(body["accuracy"]["windows"]) == 107, "Expected the retrospective P22 comparison")
    require(type(schema) is int and schema in (1, 2), "Unknown diagnostic protocol")
    version = {} if schema == 1 else dict(monthly_log_tie=str(LOG_TIE))
    return dict(schema=schema, **version, forecast_sha256=pin, forecast_plan_sha256=packet["plan_sha256"],
                question="How dependent is the faster forecast comparison on a few months?",
                reference="baseline", candidate="ewma", costs_bp=[5, 15],
                attribution="prior_weight_gap_linked_by_future_baseline_growth",
                concentration="paired_monthly_log_growth", omissions=["top1_positive", "top3_positive", "2020"],
                drawdowns="both_accounts_on_each_max_drawdown_interval",
                uncertainty=dict(method="paired_circular_blocks", months=list(bootstrap.BLOCKS),
                                 replicates=bootstrap.REPLICATES, seed=bootstrap.SEED,
                                 bounds="empirical_inverse_cdf_025_975",
                                 statistics=["fill_window_mae_difference", "annualized_relative_growth"]),
                post_hoc=True, retrospective=True, research_authorized=False, prospective_approved=False)


def _paired(body, ledgers):
    dates = [day for day in strategy_walk.sessions() if day >= "2017-01-01"]
    expected = {(key, slip) for key in ("baseline", "ewma", "passive") for slip in ("0", "10")}
    accounts = {(r["key"], r["slippage_bp"]): r for r in body["accounts"]}
    require(set(ledgers) == set(accounts) == expected, "Incomplete P22 comparisons")
    for key, rows in ledgers.items():
        account = accounts[key]
        require(account["fee_bp"] == "5" and [row["date"] for row in rows] == dates
                and digest(json_bytes(rows)) == account["ledger_sha256"]
                and D(rows[-1]["wealth_usd"]) == D(account["summary"]["ending_wealth_usd"]),
                "P22 trading path differs from its receipt")
    return accounts


def _diagnose(ledgers, slip, accounts, policy):
    from quantlab import diagnostic_attribution, diagnostic_audit, diagnostic_concentration, diagnostic_uncertainty

    a, b = (ledgers[k, slip] for k in ("baseline", "ewma"))
    attribution = diagnostic_attribution.evaluate(a, b)
    legacy = policy["schema"] == 1
    concentration = diagnostic_concentration.evaluate(a, b, legacy=legacy)
    months = concentration["months"]
    expected = [f"{y}-{m:02d}" for y in range(2017, 2026) for m in range(1, 13)]
    require([row["month"] for row in months] == expected, "Missing account month")
    growth = diagnostic_uncertainty.evaluate([D(row["log_relative"]) for row in months], metric="growth",
                                             growth_tolerance=D(policy.get("monthly_log_tie", "0")))
    old, new = D(a[-1]["wealth_usd"]), D(b[-1]["wealth_usd"])
    require(abs(D(attribution["total"]["difference_usd"]) - (new - old)) < D("1e-20")
            and abs(D(concentration["relative_return"]) - (new / old - 1)) < D("1e-20")
            and abs((1 + D(growth["estimate"])) ** 9 - new / old) < D("1e-12"),
            "Diagnostics do not reproduce P22 ending balances")
    pair = dict(cost_bp=5 + int(slip), attribution=attribution, concentration=concentration, growth=growth,
                ledger_sha256={key: accounts[key, slip]["ledger_sha256"] for key in ("baseline", "ewma")})
    diagnostic_audit.verify(pair, accounts, ledgers, slip)
    return pair


def _evaluate(root, frozen):
    from quantlab import diagnostic_uncertainty

    policy = frozen["policy"]
    pin = policy["forecast_sha256"]
    original = _get(explore_variants._folder(root / "forecasts"), pin)
    require(set(frozen) == {"creator", "frozen_utc", "policy"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(_policy(pin, original, schema=policy["schema"])),
            "Frozen diagnostic protocol changed")
    packet, ledgers = explore_forecast.replay_ledgers(root, pin)
    require(digest(json_bytes(packet)) == pin, "Source forecast changed")
    body = packet["result"]
    accounts = _paired(body, ledgers)
    with localcontext(Context(prec=60)):
        errors = [D(w["abs_error_diff"]) for w in body["accuracy"]["windows"]]
        mae = diagnostic_uncertainty.evaluate(errors, metric="mae")
        require(abs(D(mae["estimate"]) - D(body["accuracy"]["overall"]["mae_diff"])) < D("1e-12"),
                "Forecast error difference does not match P22")
        pairs = [_diagnose(ledgers, slip, accounts, policy) for slip in ("0", "10")]
    return dict(forecast_sha256=pin, mae=mae, pairs=pairs, warnings=body["warnings"],
                research_authorized=False, post_hoc=True, prospective_approved=False)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["policy"]["schema"] == 2, "Legacy diagnostics support replay only")
        require(creator == plan["creator"], "Use the original clean revision for a new run")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, identifier):
    folder = explore_variants._folder(root / "diagnostics")
    stored = _get(folder, identifier)
    key = stored["plan_sha256"]
    require(stored["result"]["forecast_sha256"] == _get(folder, key)["policy"]["forecast_sha256"],
            "Different forecast in diagnostic receipt")
    packet = _packet(root, folder, key)
    require(digest(json_bytes(packet)) == identifier, "Diagnostic receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean checkout for P23")
    if args.step == "freeze":
        pin = args.forecast_sha256
        source = _get(explore_variants._folder(root / "forecasts"), pin)
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=_policy(pin, source))
        require(_provenance() == before, "Code changed during freeze")
        return dict(state="FROZEN", sha256=_put(folder, plan), forecast_sha256=pin)
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    from quantlab.diagnostic_report import render
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during diagnostic verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Diagnostic receipt changed")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                forecast_sha256=packet["result"]["forecast_sha256"], post_hoc=True)


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "diagnostics", create=args.step == "freeze")
    strategies = explore_variants._folder(root / "strategies")
    with (strategies / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
