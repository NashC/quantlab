"""Offline comparison of P26 annual choices with three unchanged controls."""

from decimal import Decimal as D, localcontext
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _money, _pct, _pp, _signed_cash, _table
from quantlab.historian import require
from quantlab.transfer_forecast import SYMBOLS

_NAMES = dict(annual="Annual", initial="First choice", ewma="Forecast", passive="Hold 80/20")
_OUTCOMES = dict(annual="Annual", control="Control", tradeoff="Trade-off", tie="Tie")
_YEARS = list(range(2020, 2026))


def _overview(results):
    rows = []
    for symbol in SYMBOLS:
        for case in results[symbol]["cases"]:
            accounts = case["accounts"]
            diff = D(accounts["annual"]["ending_wealth_usd"]) - D(accounts["ewma"]["ending_wealth_usd"])
            pairs = case["full"]
            rows.append((f"{symbol} · {case['cost_bp']} bp", _signed_cash(diff),
                         _pp(D(pairs["ewma"]["drawdown_relief"]), signed=True),
                         *(_OUTCOMES[pairs[k]["outcome"]] for k in ("ewma", "initial", "passive"))))
    return _table("Comparison summary", ["ETF · cost", "Wealth gap", "Drawdown relief",
                  "vs forecast", "vs first choice", "vs hold"], rows)


def _updates(results):
    rows = []
    for symbol in SYMBOLS:
        study = results[symbol]
        weights = [d["weight_percent"] for d in study["choices"]]
        changed = sum(a != b for a, b in zip(weights, weights[1:]))
        for case in study["cases"]:
            a, b = (case["accounts"][k] for k in ("annual", "initial"))
            wealth = D(a["ending_wealth_usd"]) - D(b["ending_wealth_usd"])
            relief = D(case["full"]["initial"]["drawdown_relief"])
            later = [year["pairs"]["initial"] for year in case["years"][1:]]
            better = sum(D(p["drawdown_relief"]) > D("1e-40") for p in later)
            worse = sum(D(p["drawdown_relief"]) < D("-1e-40") for p in later)
            rows.append((f"{symbol} · {case['cost_bp']} bp", str(changed), _signed_cash(wealth),
                         _pp(relief, signed=True), a["trough"] or "—", b["trough"] or "—",
                         str(better), str(worse)))
    return _table("Annual updates", ["ETF · cost", "Changes", "Wealth gap", "Drawdown relief",
                  "Annual low", "First choice low", "Milder years", "Deeper years"], rows)


def _weights(results):
    rows = []
    for symbol in SYMBOLS:
        cells = []
        for d in results[symbol]["choices"]:
            weight = d["weight_percent"]
            label = "0%*" if d["fallback"] else f"{weight}%"
            cells.append(f'<td style="--weight:{weight}%">{label}</td>')
        rows.append(f'<tr><th scope="row">{symbol}</th>{"".join(cells)}</tr>')
    headings = "".join(f'<th scope="col">{y}</th>' for y in _YEARS)
    return f"""<div class="metrics" role="region" tabindex="0" aria-label="January weights">
    <table class="weights"><thead><tr><th scope="col">ETF</th>{headings}</tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div>"""


def _case(symbol, case):
    label = f"{symbol} · {case['cost_bp']} bp"
    accounts, years = [], []
    for key, name in _NAMES.items():
        a = case["accounts"][key]
        accounts.append((name, _money(a["ending_wealth_usd"]), _pct(a["cagr"]), _pct(a["max_drawdown"]),
                         _pct(a["volatility"]), _pct(a["mean_weight"]), _money(a["cost_usd"]), _pct(a["turnover"])))
    for year in case["years"]:
        row = year["accounts"]
        years.append((str(year["year"]), *(_pct(row[k]["total_return"]) + " / " + _pct(row[k]["max_drawdown"])
                                             for k in _NAMES)))
    totals = _table(label + " accounts", ["Method", "Wealth", "CAGR", "Max drawdown", "Volatility",
                                         "Mean ETF weight", "Costs", "Turnover"], accounts)
    annual = _table(label + " years", ["Year", *_NAMES.values()], years)
    return f"""<h3>{label}</h3>{totals}<p class="caption">Calendar return / maximum drawdown</p>{annual}"""


def _detail(symbol, study):
    rows = []
    for d in study["choices"]:
        eligible = ", ".join(f"{w}%" for w in d["eligible_percent"]) or "None · fallback"
        rows.append((str(d["year"]), d["start"], d["through"], d["fill_date"], eligible, f"{d['weight_percent']}%"))
    decisions = _table(symbol + " choices", ["Year", "Start", "Through", "First fill", "Eligible weights", "Used"], rows)
    return f"""<section><details><summary>{symbol} · Decisions and account history</summary>
    <h3>Three prior calendar years</h3>{decisions}
    {''.join(_case(symbol, c) for c in study["cases"])}</details></section>"""


def render(packet):
    body = packet["result"]
    results = body["results"]
    require(packet["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and set(results) == set(SYMBOLS), "Expected retrospective P26 results")
    hashes = [("P26 result", digest(json_bytes(packet))), ("P26 plan", packet["plan_sha256"]),
              ("P25 result", body["allocation_sha256"]), ("P18 source", body["source_sha256"])]
    matched = []
    for symbol in SYMBOLS:
        study = results[symbol]
        cases = study["cases"]
        require([d["year"] for d in study["choices"]] == _YEARS
                and [c["cost_bp"] for c in cases] == [5, 15], "Incomplete P26 choices or costs")
        if all(c["full"]["ewma"]["outcome"] in ("annual", "tie") for c in cases):
            matched.append(symbol)
        for case in cases:
            require(set(case["accounts"]) == set(_NAMES) and [y["year"] for y in case["years"]] == _YEARS,
                    "Incomplete P26 accounts or scoring years")
            hashes.extend((f"{symbol} · {case['cost_bp']} bp · {name}", case["accounts"][k]["ledger_sha256"])
                          for k, name in _NAMES.items())
    with localcontext(prec=60):
        overview = _overview(results)
        updates = _updates(results)
        details = "".join(_detail(s, results[s]) for s in SYMBOLS)
    warnings = "".join(f"<li>{escape(w)}</li>" for w in body["warnings"])
    provenance = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in hashes)
    style = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    base-uri 'none'; form-action 'none'"><title>Annual allocation study · QuantLab</title>
    <style>{style}
    section{{margin-bottom:16px}}p{{max-width:940px}}details{{border:0;padding:0}}summary{{font-size:17px}}
    .metrics{{margin-top:12px}}th,td{{padding:10px 8px}}tbody tr:first-child td{{font:inherit}}
    .weights td{{background:linear-gradient(to right,var(--a) var(--weight),transparent 0)
    left bottom / 100% 4px no-repeat;min-width:52px}}
    h3{{margin:20px 0 6px}}.caption{{margin:12px 0 0}}
    @media(max-width:1000px){{th,td{{padding:9px 5px}}tr th:first-child{{position:sticky;left:0;
    background:var(--paper);z-index:1}}}}
    </style></head><body><header><div><strong>QuantLab</strong><span>Annual allocations</span>
    <small>Exploratory</small></div></header><main>
    <div class="period">2020–2025<span>Four ETFs · Six January decisions each · Two costs</span></div>
    <h1>Could one decision each January match the forecast?</h1>
    <p class="intro">For <strong>{len(matched)} of 4</strong> ETFs, the annual rule matched or exceeded
    the forecast’s ending wealth with no deeper maximum drawdown at both costs.</p>
    <section><h2>What changed over six years?</h2>
    <p>Every account began with $10,000. Both gaps compare Annual with Forecast.
    Positive numbers mean more wealth or a smaller loss for Annual.</p>{overview}
    <p class="caption">Annual or Control means that method led on at least one measure and did no worse
    on the other. A trade-off means greater wealth came with a deeper drawdown. Each control is named
    in its column heading.</p></section>
    <section><h2>Did changing the first choice help?</h2>
    <p>Both accounts rebalance monthly. Only Annual changes its target after 2020.
    Positive gaps favor Annual over keeping the first weight. The change count records shifts in the
    target across five January reviews.</p>{updates}
    <p class="caption">Low dates mark the worst drawdown in each account. A loss before the first
    weight change can determine both six-year drawdowns. Milder and deeper years compare the two
    accounts within each calendar year from 2021 through 2025, excluding ties.</p></section>
    <section><h2>What weight did the rule choose?</h2>
    <p>Each January, take the highest ETF weight from 0% to 80% in ten-point steps whose maximum drawdown
    over the prior three years was no deeper than the forecast’s. Put the remainder in BIL. Reset to these
    weights monthly.</p>{_weights(results)}
    <p class="caption">The selection uses 5 bp costs in every year. An asterisk marks a fallback to BIL
    when no weight qualified. Past drawdown sets a comparison threshold and cannot cap future losses.</p></section>
    <h2>Inspect the decisions and results</h2>
    <p>First choice resets monthly to the original 2020 weight. Forecast updates monthly using recent
    volatility. Hold 80/20 buys once. Trading costs apply to both purchases and sales, including entry.
    Annual rows reset the drawdown peak each January while carrying prior positions forward.</p>{details}
    <section><h2>Evidence limits</h2>
    <p>All six scoring years were already seen when this rule was designed. The overlapping training
    periods use surviving funds. This retrospective exercise grants no approval for future trading.</p>
    <details><summary>Warnings and receipt hashes</summary><ul>{warnings}</ul><dl>{provenance}</dl>
    </details></section></main></body></html>"""
