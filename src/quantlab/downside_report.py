"""P32 private risk dashboard with no network or script dependencies."""

from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab import downside_crises, downside_study, resilience_study
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _money, _pct, _pp, _table
from quantlab.historian import require

LABELS = {"spy_80": "SPY/BIL 80/20", "bills_40": "SPY/BIL 60/40", "equal": "Equal weight"}


def _label(key):
    if key in LABELS:
        return LABELS[key]
    return key.replace("_", " ").title() + (" ★" if key in resilience_study.PRIMARY else "")


def _panel(keys, result, suffix):
    paths, risks, periods, bars, dates = [], [], [], [], []
    for key in keys:
        label = _label(key)
        account, sample = result["accounts"][key], result["samples"][key]
        summary, episodes = account["summary"], account["episodes"]
        deep, long = episodes["deepest"], episodes["longest"]
        paths.append((label, _pct(summary["cagr"]), _money(summary["ending_wealth_usd"]),
                      _pct(summary["max_drawdown"]), deep["peak"], deep["trough"], deep["recovery"] or "Open",
                      deep["underwater_sessions"], long["underwater_sessions"], episodes["open_sessions"]))
        values = [D(sample["frequencies"][str(t)]) for t in (10, 20, 30, 40)]
        require(1 >= values[0] >= values[1] >= values[2] >= values[3] >= 0
                and 0 <= D(sample["median"]) <= D(sample["p95"]) <= 1, "Invalid loss distribution")
        require(all(v * 2000 == (v * 2000).to_integral_value() for v in values), "Invalid draw count")
        risks.append((label, _pct(sample["median"]), _pct(sample["p95"]), *map(_pct, values)))
        bars.append(f'<div class="risk"><span>{label}</span><div class="track">'
                    f'<div style="width:{_pct(values[2])}"></div></div><b>{_pct(values[2])}</b></div>')
        require([p["name"] for p in account["crises"]] == [w[0] for w in downside_crises.WINDOWS],
                "Unmatched crisis windows")
        dates.append((label, *(f'{p["trough"]} / {p["recovery"] or "Open"}' if p["trough"] else "No loss"
                               for p in account["crises"])))
        periods.append((label, *(_pct(p["total_return"]) + " / " + _pct(p["max_drawdown"])
                                 for p in account["crises"])))
    loss = _table("Thresholds" + suffix, ["Portfolio", "Median", "95th percentile", "≥10%", "≥20%", "≥30%", "≥40%"], risks)
    path = _table("Recovery" + suffix, ["Portfolio", "CAGR", "Wealth", "Loss", "Peak", "Trough", "Recovered",
                                      "Deepest", "Longest", "Still open"], paths)
    stress = _table("Stress" + suffix, ["Portfolio", *(w[0] for w in downside_crises.WINDOWS)], periods)
    timing = _table("Crisis dates" + suffix, ["Portfolio", *(w[0] for w in downside_crises.WINDOWS)], dates)
    return f"""<h2>Share of paths losing at least 30%</h2>{''.join(bars)}
    <h2>Maximum loss across 2,000 paths</h2>{loss}
    <h2>Historical growth and recovery</h2>
    <p>Dates describe the deepest drawdown. The final three columns count trading closes below the prior
    peak for the deepest, longest and still-open episodes. Recovery closes are excluded.</p>{path}
    <h2>Crisis return / maximum loss</h2>
    <p>Each window starts at the previous close or initial cash. The first two windows overlap.</p>{stress}
    <h2>Crisis trough / recovery</h2>
    <p>Recovery can follow the window. Open means the prior peak was still unrecovered at the final close.</p>{timing}"""


def render(packet):
    result = packet["result"]
    grid = list(resilience_study.design())
    visible = [*downside_study.CONTROLS, *grid]
    matches = ["matched_" + k for k in grid]
    require(result["accounts"].keys() == result["samples"].keys() == set(visible+matches)
            and result["attribution"].keys() == set(grid) and result["retrospective"] is True
            and packet["research_authorized"] is result["research_authorized"] is result["prospective_approved"] is False,
            "Incomplete downside comparison")
    rows = [(_label(k), *(_pp(result["attribution"][k][f], True)
            for f in ("diversification", "allocation", "timing", "total"))) for k in grid]
    differences = _table("Loss relief", ["Rule", "Diversification", "Allocation", "Timing and costs", "Total"], rows)
    notes = {f"{s} · {w}" for screen in result["screens"].values() for s, row in screen["instruments"].items()
             for w in row["warnings"]}
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Downside risk · QuantLab</title><style>{css}
    section{{margin-bottom:18px}}h2{{margin:22px 0 12px}}p{{max-width:880px;color:var(--dim)}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}th,td{{padding:10px 7px}}
    tbody tr:first-child td{{font:inherit}}code{{overflow-wrap:anywhere}}summary{{padding:10px 0}}
    .risk{{display:grid;grid-template-columns:minmax(95px,26%) 1fr 68px;gap:8px;align-items:center;
    margin:8px 0;font-size:13px}}.risk b{{text-align:right}}.track{{background:var(--line);border-radius:4px}}
    .track div{{height:12px;background:var(--a);border-radius:4px}}</style></head>
    <body><header><div><strong>QuantLab</strong><span>Downside risk</span><small>Exploratory</small></div></header>
    <main><div class="period">2008–2025<span>12 ETFs · Monthly · 5 bp per traded dollar</span></div>
    <h1>How deep and long were losses?</h1>
    <p>Each account starts with $10,000. ★ marks the original P30 settings. Numbers beside strategies
    count trading sessions in the lookback. Losses are declines from a running peak.</p>
    <section><p>Each simulated history joins randomly sampled 126-session blocks of realized net returns.
    The same blocks apply across accounts. Entry costs apply once. These frequencies depend on past market
    conditions and do not predict future probabilities.</p>{_panel(visible, result, "")}</section>
    <section><h2>What changed versus monthly 80/20?</h2>
    <p>Positive numbers indicate smaller losses in percentage points. For relative momentum the first step
    switches to an equal mix of eleven funds with 20% in BIL. SPY rules skip that step. Allocation then
    moves to a fixed mix fitted to average holdings. The final step switches to the actual rule.
    These differences depend on the comparison order and may span different loss dates.</p>{differences}
    <details><summary>Inspect all nine hindsight matches</summary>
    <p>These controls use full-history exposure and cannot be implemented in advance.</p>
    {_panel(matches, result, " matched")}</details>
    <details><summary>Limitations and receipts</summary><p>Single-provider data, surviving funds and repeated
    comparisons limit conclusions. Resampling preserves trading costs within blocks without refitting signals.</p>
    <ul>{''.join('<li>'+escape(n)+'</li>' for n in sorted(notes))}</ul>
    <p>P32 result <code>{digest(json_bytes(packet))}</code></p><p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>P31 result <code>{escape(result["resilience_sha256"])}</code></p></details></section></main></body></html>"""
