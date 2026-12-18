"""P25 offline allocation comparisons, with no performance-based selection."""

from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.allocation_grid import WEIGHTS
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _money, _pct, _table
from quantlab.historian import require
from quantlab.transfer_forecast import SYMBOLS

_FIXED = {f"fixed_{w}": f"{w}%" for w in WEIGHTS}
_NAMES = {"ewma": "Recent", "baseline": "Equal", "passive": "Hold 80/20", **_FIXED}
_OUTCOMES = {"control": "Alternative", "ewma": "Recent", "tradeoff": "Trade-off", "tie": "Tie"}


def _weights(period):
    return ", ".join(_FIXED[k] for k in period["fixed_no_worse"]) or "None"


def _overview(results):
    rows = []
    for symbol in SYMBOLS:
        low, high = (case["analysis"] for case in results[symbol])
        common = [k for k in _FIXED if all(k in a["full"]["fixed_no_worse"] for a in (low, high))]
        rows.append((symbol, _weights(low["full"]), _weights(high["full"]),
                     ", ".join(_FIXED[k] for k in common) or "None"))
    return _table("Full period", ["ETF", "5 bp", "15 bp", "Both costs"], rows)


def _shared(low, high):
    """A match needs the very same weight, dates and ETF under both costs."""
    shared = []
    for a, b in zip(low, high, strict=True):
        require((a["start"], a["through"]) == (b["start"], b["through"]),
                "Misaligned allocation windows")
        shared.append(set(a["fixed_no_worse"]).intersection(b["fixed_no_worse"]))
    return shared


def _consistency(results):
    rows = []
    for symbol in SYMBOLS:
        low, high = (case["analysis"] for case in results[symbol])
        shared = _shared(low["windows"], high["windows"])
        common = set(low["full"]["fixed_no_worse"]).intersection(high["full"]["fixed_no_worse"])
        repeat = [f"{name} in {sum(key in w for w in shared)}/73" for key, name in _FIXED.items() if key in common]
        rows.append((symbol, ", ".join(repeat) or "No full-period match", f"{sum(map(bool, shared))}/73"))
    return _table("Same weight at both costs", ["ETF", "Full-period weight", "Any weight"], rows)


def _outcomes(results):
    rows = []
    for symbol in SYMBOLS:
        for case in results[symbol]:
            pairs = case["analysis"]["full"]["pairs"]
            outcomes = [pairs[k]["outcome"] for k in _FIXED]
            rows.append((f"{symbol} · {case['cost_bp']} bp", *(outcomes.count(k) for k in _OUTCOMES)))
    return _table("Full-period outcomes", ["ETF · cost", "Fixed", "Recent", "Trade-off", "Tie"], rows)


def _matrix(results):
    cells = []
    for symbol in SYMBOLS:
        for case in results[symbol]:
            analysis = case["analysis"]
            row = [f"<th scope='row'>{symbol} · {case['cost_bp']} bp</th>"]
            for key in _FIXED:
                counts = analysis["rolling_counts"][key]
                number = counts["control"] + counts["tie"]
                row.append(f'<td style="--share:{number * 100 / 73:.2f}%">{number}</td>')
            row.append(f'<td><b>{analysis["any_fixed_windows"]}</b></td>')
            cells.append("<tr>" + "".join(row) + "</tr>")
    labels = "".join(f'<th scope="col">{w}%</th>' for w in WEIGHTS)
    return f"""<div class="metrics" role="region" aria-label="Three-year windows" tabindex="0">
    <table class="matrix"><thead><tr><th scope="col">ETF · cost</th>{labels}<th scope="col">Any</th></tr></thead>
    <tbody>{''.join(cells)}</tbody></table></div>"""


def _case(symbol, case):
    label = f"{symbol} · {case['cost_bp']} bp"
    analysis = case["analysis"]
    accounts, counts, episodes = [], [], []
    for key, name in _NAMES.items():
        values = case["accounts"][key]
        outcome = _OUTCOMES[analysis["full"]["pairs"][key]["outcome"]] if key != "ewma" else "Reference"
        accounts.append((name, _money(values["ending_wealth_usd"]), _pct(values["cagr"]),
                         _pct(values["max_drawdown"]), _pct(values["volatility"]), _pct(values["mean_weight"]),
                         _money(values["cost_usd"]), _pct(values["turnover"]), outcome))
        episodes.append((name, values["peak"] or "—", values["trough"] or "—",
                         values["recovery"] or ("Pending" if D(values["max_drawdown"]) else "—")))
        if key != "ewma":
            row = analysis["rolling_counts"][key]
            counts.append((name, row["control"], row["ewma"], row["tradeoff"], row["tie"]))
    comparison = _table(label + " accounts", ["Method", "Ending wealth", "CAGR", "Max drawdown",
                        "Volatility", "Mean ETF weight", "Trading costs", "Turnover", "Favored"], accounts)
    risk = _table(label + " recoveries", ["Method", "Peak", "Low", "Recovered"], episodes)
    rolling = _table(label + " outcomes", ["Method", "Alternative", "Recent", "Trade-off", "Tie"], counts)
    dates = _table(label + " windows", ["First session", "Last session", "Matching fixed weights"],
                   [(w["start"], w["through"], _weights(w)) for w in analysis["windows"]])
    return f"""<section><details class="case"><summary>{label}</summary>
    <h3>Full period · $10,000 starting capital</h3>
    <p class="caption">Alternative means the named row matched or beat recent weighting on both metrics
    and improved at least one. Recent means the reverse. A trade-off means each did better on one metric.</p>
    {comparison}
    <h3>Maximum drawdown dates</h3>{risk}
    <h3>All 73 rolling comparisons</h3>{rolling}
    <details class="dates"><summary>Inspect individual three-year windows</summary>{dates}</details>
    </details></section>"""


def render(packet):
    body = packet["result"]
    results = body["results"]
    require(packet["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and set(results) == set(SYMBOLS)
            and body["fixed_percent"] == list(WEIGHTS), "Expected all retrospective allocation comparisons")
    hashes = [("P25 result", digest(json_bytes(packet))), ("P25 plan", packet["plan_sha256"]),
              ("P24 transfer", body["transfer_sha256"]), ("P18 source", body["source_sha256"])]
    matched = []
    for symbol in SYMBOLS:
        cases = results[symbol]
        require([c["cost_bp"] for c in cases] == [5, 15] and all(set(c["accounts"]) == set(_NAMES)
                and len(c["analysis"]["windows"]) == 73 for c in cases), "Incomplete allocation report")
        if set.intersection(*(set(c["analysis"]["full"]["fixed_no_worse"]) for c in cases)):
            matched.append(symbol)
        for case in cases:
            hashes.extend((f"{symbol} · {case['cost_bp']} bp · {name}", case["accounts"][k]["ledger_sha256"])
                          for k, name in _NAMES.items())
    provenance = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in hashes)
    warnings = "".join(f"<li>{escape(w)}</li>" for w in body["warnings"])
    details = "".join(_case(s, c) for s in SYMBOLS for c in results[s])
    style = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    base-uri 'none'; form-action 'none'"><title>Fixed allocation comparison · QuantLab</title>
    <style>{style}
    section{{margin-bottom:14px}}p{{max-width:940px}}details{{border:0;padding:0}}summary{{font-size:17px}}
    .dates{{margin-top:18px}}.dates .metrics{{max-height:360px}}.metrics{{margin-top:12px}}
    th,td{{padding:10px 8px}}tbody tr:first-child td{{font:inherit}}.matrix td{{min-width:55px}}
    .matrix td:not(:last-child){{background:linear-gradient(to right,var(--a) var(--share),transparent 0)
    left bottom / 100% 4px no-repeat}}.matrix td:last-child{{border-left:1px solid var(--line)}}
    h3{{margin-bottom:6px}}.caption{{margin-top:6px}}.dates thead th{{position:sticky;top:0;background:var(--paper)}}
    @media(max-width:1000px){{th,td{{padding:9px 5px}}tr th:first-child{{position:sticky;left:0;
    background:var(--paper);z-index:1}}thead tr th:first-child{{z-index:2}}}}
    </style></head><body><header><div><strong>QuantLab</strong><span>Fixed allocations</span>
    <small>Exploratory</small></div></header><main>
    <div class="period">2017–2025<span>Four ETFs · Two trading costs · Previously seen history</span></div>
    <h1>Could a fixed weight match the forecast?</h1>
    <p class="intro">For <strong>{len(matched)} of 4</strong> ETFs, at least one fixed weight matched or exceeded
    the recent forecast’s ending wealth with no deeper maximum drawdown at both costs.</p>
    <section><h2>Which weights met both conditions?</h2>
    <p>Each month, reset the ETF to the percentage shown and put the rest in BIL. Recent weighting adjusts
    exposure using the last 63 daily returns, a 10% volatility target and an 80% cap.</p>{_overview(results)}
    <p class="caption">Both costs requires the same weight at 5 and 15 basis points per traded dollar.
    None means no tested weight met both conditions. A portfolio may still lead on one measure.</p></section>
    <section><h2>How often was there a trade-off?</h2>
    <p>Each row covers all nine fixed weights over the full period. Fixed or Recent means that method
    led on at least one measure and did no worse on the other. For a trade-off, the account with more
    wealth also had the deeper drawdown.</p>{_outcomes(results)}</section>
    <section><h2>Did the same weight hold up at both costs?</h2>
    <p>Each count uses 73 overlapping three-year windows. The middle column follows only weights that
    matched over the full period. The last allows the weight to vary by window. Both require a single
    weight to match at both costs in the same window.</p>{_consistency(results)}
    <p class="caption">These weights were identified in hindsight. Adjacent windows share 35 months,
    so these counts are not independent trials or estimates of future success.</p></section>
    <section><h2>How often did a fixed weight match or improve both?</h2>
    <p>Each cell counts qualifying three-year windows out of 73. Bars show that count on the same scale.
    The last column counts each window once if any weight qualified, even when several did.</p>
    {_matrix(results)}
    <p class="caption">Each window begins at the previous close or initial capital. Holdings carry forward.
    The peak resets for measuring daily drawdowns.
    The “Any” column permits a different weight in each window and cannot describe a single investable rule.</p></section>
    <h2>Inspect each comparison</h2><p class="caption">Equal uses the slower volatility forecast.
    Hold 80/20 buys once and lets the weights drift. The 80% fixed account rebalances monthly.
    The 0% account holds only BIL.</p>{details}
    <section><h2>Research limits</h2>
    <p>The four surviving ETFs share dates and a reserve asset. The tested weights were fixed before this
    calculation, after reviewing P24. Looking back at the matching weights provides no independent validation
    or authorization to trade.</p>
    <details><summary>Warnings and receipt hashes</summary><ul>{warnings}</ul><dl>{provenance}</dl></details>
    </section></main></body></html>"""
