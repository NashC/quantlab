"""P57 · Compare timing with constant allocations at the same average exposure."""

from decimal import Context, Decimal as D, localcontext
from html import escape
from pathlib import Path
import re

from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.historian import require
from quantlab.momentum_report import FEES, SYMBOLS, YEARS

LAGS = ("0", "1", "5")
LABELS = {"strategy": "Momentum", "monthly": "Monthly", "matched": "Matched"}


def _read(account):
    require(re.fullmatch("[0-9a-f]{64}", account["ledger_sha256"])
            and account["years"].keys() == set(YEARS), "Missing exposure evidence")
    metrics = {k: D(account[k]) for k in ("cagr", "max_drawdown", "mean_weight", "turnover", "cost_usd")}
    require(all(v.is_finite() for v in metrics.values())
            and 0 <= metrics["max_drawdown"] <= 1 and 0 <= metrics["mean_weight"] <= 1
            and metrics["turnover"] >= 0 and metrics["cost_usd"] >= 0, "Invalid exposure metrics")
    annual = [D(account["years"][year]) for year in YEARS]
    compound = D(1)
    for change in annual:
        require(change.is_finite() and change > -1, "Invalid calendar return")
        compound *= 1 + change
    require(abs(compound - 1 - D(account["total_return"])) < D("1e-40")
            and abs(compound * 10000 - D(account["ending_wealth_usd"])) < D("1e-36"),
            "Calendar returns do not reconcile")
    return dict(metrics, years=annual)


def _tables(groups):
    gaps, levels, calendar, stress = [], [], [], []
    require(groups.keys() == set(SYMBOLS), "Incomplete exposure universe")
    for symbol in SYMBOLS:
        require(groups[symbol].keys() == set(FEES), "Incomplete fee grid")
        for fee in FEES:
            require(groups[symbol][fee].keys() == set(LAGS), "Incomplete delay grid")
            for lag in LAGS:
                case = groups[symbol][fee][lag]
                target = D(case["matched_target"])
                require(target.is_finite() and 0 <= target <= D(".8")
                        and case["accounts"].keys() == LABELS.keys(), "Invalid exposure controls")
                rows = {k: _read(case["accounts"][k]) for k in LABELS}
                rule = rows["strategy"]
                require(abs(rule["mean_weight"] - rows["matched"]["mean_weight"]) <= D("1e-10"),
                        "Exposure match outside tolerance")
                prefix = (symbol, fee, lag)
                attribution = case["attribution"]
                omitted = {y: D(x) for y, x in attribution["omit_year_gap"].items()}
                require(omitted.keys() == set(YEARS) and all(v.is_finite() for v in omitted.values()),
                        "Incomplete year omissions")
                vol = [D(attribution["annual_volatility"][key]) for key in ("strategy", "matched")]
                require(all(x.is_finite() and x >= 0 for x in vol), "Invalid volatility")
                stress.append((*prefix, *(f"{v:.2%}" for v in vol),
                               *(f'{D(attribution[key]):+.4f}' for key in ("timing_log_gap", "exposure_log_gap")),
                               f"{min(omitted.values()):+.4f}", f"{max(omitted.values()):+.4f}"))
                for k, label in LABELS.items():
                    r = rows[k]
                    weight = {"strategy": "0 or 80%", "monthly": "80%", "matched": f"{target:.4%}"}[k]
                    levels.append((*prefix, label, weight, f'{r["mean_weight"]:.3%}', f'{r["cagr"]:.3%}',
                                   f'{r["max_drawdown"]:.3%}', f'{r["turnover"]:.2f}', f'{r["cost_usd"]:,.2f}'))
                    if k != "strategy":
                        wins = sum(x > y for x, y in zip(rule["years"], r["years"], strict=True))
                        diffs = [100*(rule[key] - r[key]) for key in ("cagr", "max_drawdown", "mean_weight")]
                        gaps.append((*prefix, label, *(f"{d:+.3f}" if abs(d) >= D(".0005") else "0.000"
                                                       for d in diffs), f"{wins} / 9"))
                for i, year in enumerate(YEARS):
                    calendar.append((*prefix, year, *(f'{rows[k]["years"][i]:.2%}' for k in LABELS)))
    common = ["ETF", "Fee bp", "Lag"]
    return (_table("Differences", common + ["Control", "Growth pp", "Drawdown pp", "Exposure pp", "Years ahead"], gaps),
            _table("Accounts", common + ["Rule", "ETF target", "Mean ETF", "CAGR", "Max loss", "Turnover ×", "Cost USD"], levels),
            _table("Attribution", common + ["Momentum vol", "Matched vol", "Timing", "Exposure", "Min omit", "Max omit"], stress),
            _table("Years", common + ["Year", *LABELS.values()], calendar))


def render(packet):
    result = packet["result"]
    policy = result["policy"]
    require(packet["schema"] == 1 and packet["research_authorized"] is policy["research_authorized"] is False
            and policy["retrospective"] is True and re.fullmatch("[0-9a-f]{64}", packet["plan_sha256"]),
            "Invalid exposure study")
    with localcontext(Context(prec=65)):
        gaps, levels, stress, years = _tables(result["groups"])
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Momentum and exposure · QuantLab</title><style>{css}
    code,p{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Exposure</span><small>Exploratory</small></header>
    <main><div class="period">2017–2025<span>Four ETFs</span></div>
    <h1>How much did timing matter at equal average exposure?</h1>
    <p>Momentum targets 80% in the ETF after a positive 252-session return at month end and zero otherwise.
    BIL holds the balance. Monthly always targets 80%. Matched uses a constant target chosen separately
    for each case to reproduce momentum’s average ETF weight between closes.</p>
    <p><strong>Retrospective only.</strong> Matching uses the full period, including future observations.
    Equal average exposure can still leave different risks. These comparisons cannot establish timing skill.</p>
    <h2>Momentum minus control</h2>
    <p>Positive growth means higher annualized return. Positive drawdown means a deeper loss.
    Exposure compares average ETF weights. All three gaps use percentage points.
    Years ahead counts strictly higher calendar returns before rounding.</p>{gaps}
    <h2>Risk and sensitivity to individual years</h2>
    <p>Volatility annualizes the sample deviation of daily net returns using 252 sessions.
    Timing compares momentum with Matched. Exposure compares Matched with Monthly.
    Both columns show cumulative log growth differences, including costs.
    Min and max omit show the range of timing gaps after dropping each calendar year in turn,
    holding the remaining realized returns fixed.</p>{stress}
    <h2>Accounts after trading costs</h2>
    <p>Each account starts with $10,000 at the same close. Lag adds trading sessions to every subsequent
    monthly fill for all three accounts. Zero lag means the first close after month end.
    Fees apply per dollar traded including entry. Turnover sums traded fractions.</p>{levels}
    <h2>Calendar returns</h2>
    <p>Positions carry across years. The first year includes entry costs. All cases reuse the same years.</p>{years}
    <h2>Source notes</h2>
    {''.join('<p>' + escape(item) + '</p>' for item in result["warnings"])}
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
