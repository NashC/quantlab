"""Self-contained P24 comparison. Keep the SPY replication separate from the three transfers."""

from decimal import Context, Decimal as D, localcontext
from html import escape
from pathlib import Path

from quantlab import explore_forecast
from quantlab.codec import digest, json_bytes
from quantlab.diagnostic_report import _counts, _ranges, _relative
from quantlab.forecast_report import _money, _pct, _pp, _signed_cash, _table
from quantlab.historian import require
from quantlab.transfer_forecast import SYMBOLS

_NAMES = {"SPY": "US stocks", "GLD": "Gold", "QQQ": "Nasdaq-100", "EFA": "Developed markets outside North America"}
_METHODS = {"baseline": "Equal", "ewma": "Recent", "passive": "Passive 80/20"}


def _outcomes(item, slip, reference="baseline"):
    accounts = {r["key"]: r["summary"] for r in item["accounts"] if r["slippage_bp"] == slip}
    old, new = accounts[reference], accounts["ewma"]
    return (_signed_cash(D(new["ending_wealth_usd"]) - D(old["ending_wealth_usd"])),
            _pp(D(old["max_drawdown"]) - D(new["max_drawdown"]), True))


def _reason(review):
    checks = review["checks"]
    failed = []
    if not checks["lower_mae"]:
        failed.append("overall error")
    if not checks["lower_mae_without_each_fill_year"]:
        failed.append("year omissions")
    for metric, label in (("wealth", "wealth"), ("drawdown", "drawdown")):
        costs = [str(bp) for bp in (5, 15) if not checks[f"{metric}_{bp}bp"]]
        if costs:
            failed.append(f"{label} at {' and '.join(costs)} bp")
    return "Failed checks include " + ", ".join(failed) + "." if failed else "All six checks passed."


def _uncertainty(item):
    def count(series):
        return sum(D(b["lower"]) <= 0 <= D(b["upper"]) for b in series["blocks"])
    error = count(item["mae"])
    growth = sum(count(p["growth"]) for p in item["pairs"])
    return f"{error} of 3 error ranges and {growth} of 6 growth ranges include zero."


def _card(symbol, item):
    accuracy = item["accuracy"]
    count = sum(D(s["mae_diff"]) < 0 for s in accuracy["leave_one_year_out"].values())
    cash, relief = _outcomes(item, "0")
    status = "Passed" if item["review"]["all_passed"] else "Did not pass"
    return f"""<section><div class="tag">{status}</div><h2>{symbol}</h2>
    <span class="caption">{_NAMES[symbol]}</span>
    <div class="line">Absolute error gap <b>{escape(_pp(accuracy['overall']['mae_diff'], True))}</b></div>
    <div class="line">Year omissions with lower error <b>{count} / 9</b></div>
    <div class="line">Wealth gap · 5 bp <b>{cash}</b></div>
    <div class="line">Drawdown relief · 5 bp <b>{escape(relief)}</b></div>
    <p class="reason">{_reason(item['review'])}</p>
    <p class="caption ranges">{_uncertainty(item)}</p></section>"""


def _detail(symbol, item):
    accounts = []
    for r in item["accounts"]:
        s = r["summary"]
        accounts.append((_METHODS[r["key"]], 5 + int(r["slippage_bp"]), _money(s["ending_wealth_usd"]),
                         _pct(s["max_drawdown"]), _pct(s["mean_weight"]), _money(s["cost_usd"]),
                         _pct(s["turnover"])))
    trading = _table(symbol + " portfolios",
                     ["Method", "Cost (bp)", "Ending wealth", "Max loss", "Mean ETF weight", "Costs", "Turnover"],
                     accounts)
    sensitivity, series = [], [("Error", item["mae"])]
    for pair in item["pairs"]:
        c, cost = pair["concentration"], pair["cost_bp"]
        omitted = ", ".join(r["month"] for r in c["strongest"][:min(3, c["positive_months"])]) or "None"
        sensitivity.append((f"{cost} bp", _counts(c), _relative(c["relative_return"]),
                            _relative(c["without_top3"]), _relative(c["without_2020"]), omitted))
        series.append((f"Growth · {cost} bp", pair["growth"]))
    omissions = _table(symbol + " sensitivity",
                       ["Cost", "Calendar months", "Full", "Omit best three", "Omit 2020", "Best months removed"],
                       sensitivity)
    years = item["accuracy"]["by_fill_year"]
    annual = _table(symbol + " forecast errors", ["Fill year", "Windows", "Equal MAE", "Recent MAE", "Gap without year"],
                    [(year, row["window_count"], _pp(row["baseline_mae"]), _pp(row["ewma_mae"]),
                      _pp(item["accuracy"]["leave_one_year_out"][year]["mae_diff"], True))
                     for year, row in sorted(years.items())])
    return f"""<section><details><summary>{symbol} · {_NAMES[symbol]}</summary>
    <h3>Six portfolios</h3>{trading}
    <h3>How concentrated was the difference?</h3>
    <p class="caption">Relative growth divides recent wealth by equal wealth and subtracts one.
    Omissions remove the same dates from both paths without refitting. The best positive months were chosen
    in hindsight for each cost case. Ties absorb rounding within 10⁻⁴⁰ in monthly log growth.</p>{omissions}
    <h3>Forecast accuracy by entry year</h3>{annual}
    <h3>Paired resampling</h3>
    <p class="caption">The middle 95% of 5,000 circular block resamples describes sample sensitivity.
    Lower mean absolute error and higher annualized relative growth favor recent weighting.
    The favorable share cannot tell us the chance of future success.</p>{_ranges(series)}</details></section>"""


def render(packet):
    body = packet["result"]
    results = body["results"]
    transfers = list(SYMBOLS[1:])
    passed = [s for s in transfers if results[s]["review"]["all_passed"]]
    require(body["retrospective"] is True and body["research_authorized"] is False
            and packet["research_authorized"] is False and body["prospective_approved"] is False
            and set(results) == set(SYMBOLS) and body["transfers"] == transfers and passed == body["passed"],
            "Expected all three retrospective transfers and SPY replication")
    for item in results.values():
        require(item["review"] == explore_forecast._review(item["accuracy"], item["accounts"]),
                "Transfer screen differs from report inputs")
    with localcontext(Context(prec=60)):
        return _render(packet, results, transfers, passed)


def _render(packet, results, transfers, passed):
    body = packet["result"]
    symbols = [*transfers, "SPY"]
    summary = []
    for symbol in symbols:
        item = results[symbol]
        overall = item["accuracy"]["overall"]
        label = "SPY · replication" if symbol == "SPY" else symbol
        summary.append((label, _pp(overall["baseline_mae"]), _pp(overall["ewma_mae"]),
                        *_outcomes(item, "0"), *_outcomes(item, "10")))
    table = _table("Matched results", ["ETF", "Equal MAE", "Recent MAE", "Wealth · 5 bp", "Relief · 5 bp",
                                       "Wealth · 15 bp", "Relief · 15 bp"], summary)
    passive = _table("Passive comparison",
                     ["ETF", "Wealth · 5 bp", "Relief · 5 bp", "Wealth · 15 bp", "Relief · 15 bp"],
                     [(symbol, *_outcomes(results[symbol], "0", "passive"),
                       *_outcomes(results[symbol], "10", "passive")) for symbol in symbols])
    hashes = [("Plan", packet["plan_sha256"]), ("Result", digest(json_bytes(packet))),
              ("P22 forecast", body["forecast_sha256"]), ("P18 source", body["source_sha256"])]
    for symbol in symbols:
        if symbol in transfers:
            hashes.append((symbol + " bundle", body["bundles"][symbol]))
        hashes.extend((f"{symbol} · {_METHODS[r['key']]} · {5+int(r['slippage_bp'])} bp", r["ledger_sha256"])
                      for r in results[symbol]["accounts"])
    provenance = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in hashes)
    warnings = "".join(f"<li>{escape(w)}</li>" for w in body["warnings"])
    style = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    base-uri 'none'; form-action 'none'"><title>Forecast transfer · QuantLab</title><style>{style}
    .cards{{display:grid;gap:14px;grid-template-columns:repeat(3,minmax(0,1fr))}}
    .cards h2{{margin:0;font-size:26px}}.cards section{{padding:20px}}
    .line{{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:14px;
    padding-top:9px;margin-top:9px;border-top:1px solid var(--line)}}.line b{{white-space:nowrap}}
    .reason{{font-weight:600;line-height:1.45;margin:14px 0 6px}}
    .ranges{{margin:0}}.tag{{float:right;border:1px solid var(--line);padding:3px 9px;border-radius:12px;font-size:13px}}
    section{{margin-bottom:14px}}h3{{margin:17px 0 8px}}details{{border:0;padding:0}}
    p{{max-width:940px}}summary{{font-size:17px}}.metrics{{margin-top:10px}}
    th,td{{padding:9px 6px}}tbody tr:first-child td{{font:inherit}}
    @media(max-width:1080px){{.cards{{display:block}}.cards section{{padding:16px}}}}
    @media(max-width:800px){{th,td{{padding:8px 4px}}tr th:first-child{{position:sticky;left:0;
    background:var(--paper);z-index:1}}.line{{font-size:13px}}}}
    </style></head><body><header><div><strong>QuantLab</strong><span>Forecast transfer</span>
    <small>Exploratory</small></div></header><main>
    <div class="period">2017–2025<span>Previously seen history · SPY replication verified</span></div>
    <h1>Does recent weighting help across ETFs?</h1>
    <p class="intro"><strong>{len(passed)} of 3</strong> additional ETFs passed the original SPY screen.
    The screen compares two ways of weighting each ETF’s past 63 daily returns. Each portfolio trades at the
    next close with a 10% volatility target, an 80% cap and the balance in BIL.</p>
    <div class="cards">{''.join(_card(s, results[s]) for s in transfers)}</div>
    <section><h2>Forecasts and portfolio outcomes</h2>
    <p>Recent weighting must lower mean absolute error (MAE) over 107 complete windows and after omitting each fill
    year. It must also finish with at least as much wealth and no deeper maximum loss at both trading costs.</p>
    <p class="caption">Wealth shows the difference from equal weighting on $10,000. Positive relief means a smaller
    maximum drawdown. Error and relief use percentage points. The last incomplete forecast contributes only to
    portfolio results. The cards count 95% resampling ranges that include zero across three block lengths and,
    for growth, two costs. These ranges describe sensitivity to the sample.</p>
    {table}</section>
    <section><h2>How does recent weighting compare with passive holding?</h2>
    <p>The passive account buys 80% ETF and 20% BIL once. This comparison sits outside the screen.
    Negative wealth gaps mean less ending wealth than passive. Positive relief means a shallower drawdown.</p>
    {passive}</section>
    <h2>Inspect the comparisons</h2>
    <p class="caption">Each ETF has 108 monthly forecasts. Both forecasts use the same lookback.
    Recent weighting discounts each successively older return by 6%.</p>
    {''.join(_detail(s, results[s]) for s in symbols)}
    <section><h2>How to read the evidence</h2>
    <p>These exposures share dates, the same reserve asset and some market risks. The three checks overlap.
    SPY reproduces the original comparison and is excluded from the count. These results provide no new unseen
    period or trading approval.</p>
    <details><summary>Input warnings and receipt hashes</summary><ul>{warnings}</ul><dl>{provenance}</dl></details>
    </section></main></body></html>"""
