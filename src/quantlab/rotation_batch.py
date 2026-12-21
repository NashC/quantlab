"""P63 · Six predeclared lookback and cadence cases on a single rotation universe."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from html import escape
from pathlib import Path
import re

from quantlab import rotation_rules, rotation_dates
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.historian import require

CONTROLS = {"monthly": "Equal reset", "benchmark": "Equal hold"}
METRICS = ("cagr", "total_return", "max_drawdown")


def expand(spec):
    """Validate even the fields replaced by this fixed grid."""
    base = rotation_rules.validate(spec)
    return [rotation_rules.validate(dict(base, lookback=n, frequency=f))
            for n in (63, 126, 252) for f in ("monthly", "quarterly")]


def _metrics(account, days, elapsed, fee_bp):
    count = len(days)
    summary = account["summary"]
    require(len(account["wealth"]) == len(account["drawdown"]) == count, "Different account lengths")
    peak, loss = D(10000), D(0)
    previous = peak
    annual, daily = {}, []
    for day, raw, reported in zip(days, account["wealth"], account["drawdown"], strict=True):
        wealth = D(raw)
        require(wealth.is_finite() and wealth > 0, "Invalid wealth")
        factor = wealth / previous
        annual[day[:4]] = annual.get(day[:4], D(1))*factor
        daily.append(dict(drawdown=reported, net_return=factor-1))
        previous = wealth
        peak = max(peak, wealth)
        gap = 1 - wealth/peak
        require(abs(gap-D(reported)) <= D("1e-38"), "Different daily drawdown")
        loss = max(gap, loss)
    from quantlab.rotation_audit import risk
    risk(daily, account["risk"])
    require(summary["years"].keys() == annual.keys()
            and all(abs(v-1-D(summary["years"][y])) < D("1e-38") for y,v in annual.items())
            and D(summary["ending_wealth_usd"]) == wealth, "Changed annual or final wealth")
    require(D(summary["cost_usd"]).is_finite() and D(summary["cost_usd"]) >= 0
            and (fee_bp or D(summary["cost_usd"]) == 0)
            and D(summary["turnover"]).is_finite() and D(summary["turnover"]) > 0
            and 0 <= D(summary["mean_weight"]) <= 1, "Invalid account costs or exposure")
    multiple = wealth / 10000
    expected = dict(total_return=multiple-1, max_drawdown=loss,
                    cagr=(multiple.ln()*D("365.25")/elapsed).exp()-1)
    metrics = {k: D(summary[k]) for k in METRICS}
    require(all(abs(metrics[k]-expected[k]) <= D("1e-38") for k in metrics), "Changed account summary")
    return metrics


def summarize(results):
    """Compare with each control without ranking settings or dropping a case."""
    require(isinstance(results, list) and len(results) == 6, "Expected all six rotation cases")
    base = results[0]["policy"]
    days = results[0]["days"]
    require(base["research_authorized"] is False and base["retrospective"] is True
            and re.fullmatch("[0-9a-f]{64}", base["bundle_sha256"])
            and base["starting_cash_usd"] == "10000" and base["controls"] == ["equal_hold", "equal_reset"]
            and len(days) > 1 and days == sorted(set(days))
            and days[0] == base["entry"] and days[-1] == base["through"], "Invalid rotation batch scope")
    rotation_rules.validate(base["spec"])
    entry = rotation_dates.entry(base["spec"])
    require(days == [d for d in rotation_dates.sessions(base["spec"]) if d >= entry],
            "Changed batch calendar")
    elapsed = (date.fromisoformat(days[-1])-date.fromisoformat(days[0])).days
    baseline, gaps = {}, []
    with localcontext(Context(prec=70)):
        for result, spec in zip(results, expand(base["spec"]), strict=True):
            require(json_bytes(result["policy"]) == json_bytes(dict(base, spec=spec))
                    and result["days"] == days and result["warnings"] == results[0]["warnings"],
                    "Changed rotation case or source")
            accounts = result["accounts"]
            require(accounts.keys() == {"strategy", *CONTROLS}, "Missing control")
            metrics = {k: _metrics(a, days, elapsed, spec["fee_bp"]) for k, a in accounts.items()}
            row = dict(lookback=spec["lookback"], frequency=spec["frequency"])
            for k in CONTROLS:
                # The reset control varies with cadence only. Hold never varies.
                key = k, spec["frequency"] if k == "monthly" else None
                identifier = digest(json_bytes(accounts[k]))
                require(baseline.setdefault(key, identifier) == identifier, "Changed passive control")
                row[k] = {m: str(metrics["strategy"][m] - metrics[k][m]) for m in METRICS}
            gaps.append(row)
    return gaps


def render(packet):
    result = packet["result"]
    cases = result["cases"]
    frozen = result["policy"]
    gaps = summarize(cases)
    require(frozen["schema"] == 4 and frozen["variants"] == expand(frozen["spec"])
            and all(case["policy"] == dict({k:v for k,v in frozen.items() if k != "variants"},
                                           schema=3, spec=variant)
                    for case, variant in zip(cases, frozen["variants"], strict=True)),
            "Changed sensitivity plan")
    require(packet["research_authorized"] is False and json_bytes(gaps) == json_bytes(result["sensitivity"]),
            "Changed sensitivity evidence")
    policy = cases[0]["policy"]
    spec = policy["spec"]
    rows, paired = [], []
    for case, gap in zip(cases, gaps, strict=True):
        label = f'{gap["lookback"]} · {gap["frequency"]}'
        summary = case["accounts"]["strategy"]["summary"]
        rows.append((label, *(f"{D(summary[k]):.2%}" for k in METRICS),
                     f'{D(summary["turnover"]):.2f}', f'{D(summary["cost_usd"]):,.2f}'))
        for key, name in CONTROLS.items():
            paired.append((label, name, *(f"{100*D(gap[key][k]):+.3f}" for k in METRICS)))
    levels = _table("Six strategies", ["Sessions · reset", "CAGR", "Total return", "Max loss",
                                        "Turnover ×", "Cost USD"], rows)
    differences = _table("Paired differences", ["Sessions · reset", "Control", "CAGR pp",
                                                 "Total return pp", "Max loss pp"], paired)
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>Rotation sensitivity</title><style>{css}code{{overflow-wrap:anywhere}}</style>
    <main><p>QuantLab · Exploratory · {escape(policy['entry'])} to {escape(policy['through'])}</p>
    <h1>How sensitive was rotation to the settings?</h1>
    <p>Top {spec['top_n']} of {escape(', '.join(spec['symbols']))} · $10,000 · {spec['fee_bp']} bp per traded dollar.
    Cap {escape(', '.join(spec['equities']) or 'no equity funds')} at {spec['equity_cap_pct']}% combined at fills.
    BIL holds the remainder.</p>
    <p>Rank trailing total returns at period end and trade at the next close.{rotation_rules.sizing_note(spec)}
    All six cases use the same history. These related trials cannot establish a future advantage.</p>
    <section><h2>Net results</h2>{levels}</section>
    <section><h2>Rotation minus each passive control</h2>
    <p>Positive growth gaps favor rotation. Positive loss gaps mean deeper drawdowns.
    Gaps are percentage points. Equal reset uses the same schedule. Equal hold drifts after entry.
    Both start with the full universe equally weighted subject to the equity cap.</p>{differences}</section>
    <h2>Data limitations</h2>{''.join('<p>'+escape(w)+'</p>' for w in cases[0]['warnings'])}
    <p>Plan <code>{escape(packet['plan_sha256'])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></html>"""
