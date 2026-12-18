"""Offline review of post hoc P23 diagnostics."""

from decimal import Context, Decimal as D, localcontext
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.diagnostic_concentration import LOG_TIE
from quantlab.forecast_report import _pct, _pp, _signed_cash, _table
from quantlab.historian import require


def _relative(value):
    amount = D(value)
    if not amount:
        return "0.00%"
    if abs(amount) < D("0.00005"):
        return ("−" if amount < 0 else "+") + "<0.005%"
    return f"{amount:+.2%}"


def _month(row):
    log = D(row["log_relative"])
    return "Tie" if abs(log) <= LOG_TIE else _relative(log.exp() - 1)


def _counts(concentration):
    values = [D(m["log_relative"]) for m in concentration["months"]]
    wins = sum(v > LOG_TIE for v in values)
    losses = sum(v < -LOG_TIE for v in values)
    ties = len(values) - wins - losses
    if "tied_months" in concentration:
        require((wins, ties) == (concentration["positive_months"], concentration["tied_months"]),
                "Incorrect win or tie count")
    return f"{wins} wins · {ties} ties · {losses} losses"


def _attribution(pair):
    attribution = pair["attribution"]
    def row(amounts):
        return [_signed_cash(D(amounts[k + "_usd"])) for k in ("exposure", "timing", "fees", "difference")]
    values = [(r["year"], *row(r)) for r in attribution["years"]]
    values.append(("Total", *row(attribution["total"])))
    return _table(f"Attribution at {pair['cost_bp']} bp",
                  ["Earned in", "Exposure", "Timing", "Cost effect", "Total gap"], values)


def _comparison(pair):
    cost = pair["cost_bp"]
    concentration = pair["concentration"]
    weakest = concentration["weakest"][0]
    selected = [r for r in concentration["strongest"] if D(r["log_relative"]) > LOG_TIE]
    share = concentration["top3_positive_share"]
    caption = (f"The three largest positive months account for {_pct(share)} of all positive log gains."
               if share is not None else "There were no positive months.")
    labels = {"baseline": "Equal", "ewma": "Recent"}
    declines = _table(f"Drawdowns at {cost} bp", ["Peak set by", "Peak", "Low", "Equal", "Recent", "Recovered"],
                      [(labels[r["path"]], r["peak"], r["trough"], _relative(r["baseline_return"]),
                        _relative(r["ewma_return"]), r["recovery"] or "Pending") for r in concentration["drawdowns"]])
    monthly = _table(f"Months at {cost} bp", ["Month", "Relative growth"],
                     [(r["month"], _month(r)) for r in concentration["months"]])
    def describe(entry):
        return f"{escape(entry['month'])} ({escape(_month(entry))})"
    omitted = " · ".join(map(describe, selected)) or "None"
    return f"""<section><h2>{cost} bp per traded dollar</h2>
    <p class="counts"><b>{_counts(concentration)}</b></p>
    <p>{caption}</p><p class="omitted"><b>Months removed, largest gain first</b><br>{omitted}</p>
    <p>Weakest month {describe(weakest)}</p>
    <details><summary>Explain the ending dollar gap</summary>
    <p>Average SPY weight difference {_pp(pair['attribution']['mean_spy_weight_gap'], True)}.
    Exposure holds this gap constant. Timing captures deviations from it. The cost effect includes slippage.
    Each year contributes to the final dollar difference, including subsequent equal-weight growth.</p>
    {_attribution(pair)}</details>
    <details><summary>Compare drawdowns over identical dates</summary>
    <p>Each row follows one account’s worst decline and recovery. Both returns cover the same peak to low.
    Pending means the account finished below that peak.</p>{declines}</details>
    <details><summary>Inspect all 108 monthly growth ratios</summary>{monthly}</details></section>"""


def _ranges(series):
    rows = []
    for label, sample in series:
        fmt = (lambda v: _pp(v, True)) if sample["metric"] == "mae" else _relative
        for block in sample["blocks"]:
            rows.append((label, block["months"], fmt(sample["estimate"]), fmt(block["lower"]),
                         fmt(block["upper"]), "Yes" if D(block["lower"]) <= 0 <= D(block["upper"]) else "No",
                         _pct(block["favorable_fraction"])))
    return _table("Paired resampling", ["Measure", "Block (mo)", "Original", "2.5th", "97.5th", "Includes zero", "Favorable"], rows)


def _chart(pair):
    years = pair["attribution"]["years"]
    peak = max(abs(D(y["difference_usd"])) for y in years) or D(1)
    bars = []
    for row in years:
        amount = D(row["difference_usd"])
        side = "gain" if amount >= 0 else "loss"
        width = abs(amount) * 50 / peak
        bars.append(f"""<div class="year"><span>{escape(row['year'])}</span><div class="axis" aria-hidden="true">
        <i class="{side}" style="width:{width:.4f}%"></i></div><b>{_signed_cash(amount)}</b></div>""")
    return f"""<section><h2>Which years drove the gap at {pair['cost_bp']} bp?</h2>
    <p class="caption">Contribution to ending wealth · Losses left of zero, gains right</p>{''.join(bars)}</section>"""


def render(packet):
    body = packet["result"]
    require(packet["research_authorized"] is False and body["research_authorized"] is False
            and body["post_hoc"] is True and body["prospective_approved"] is False
            and [p["cost_bp"] for p in body["pairs"]] == [5, 15], "Expected paired exploratory diagnostics")
    with localcontext(Context(prec=60)):
        return _page(packet, body, body["pairs"])


def _page(packet, body, pairs):
    labels = ["Full period", "Omit best month", "Omit best three", "Omit 2020"]
    fields = ["relative_return", "without_top1", "without_top3", "without_2020"]
    table = _table("Relative growth", ["Period", "5 bp", "15 bp"],
                   [(label, *[_relative(p["concentration"][key]) for p in pairs])
                    for label, key in zip(labels, fields, strict=True)])
    series = [("Error", body["mae"])] + [(f"Growth · {p['cost_bp']} bp", p["growth"]) for p in pairs]
    hashes = [("Plan", packet["plan_sha256"]), ("Result", digest(json_bytes(packet))),
              ("P22 comparison", body["forecast_sha256"])]
    for p in pairs:
        hashes.extend((f"{key} · {p['cost_bp']} bp", value) for key, value in p["ledger_sha256"].items())
    provenance = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in hashes)
    warnings = "".join(f"<li>{escape(w)}</li>" for w in body["warnings"])
    style = Path(__file__).with_name("explore_workspace.css").read_text()
    gap = _signed_cash(D(pairs[0]["attribution"]["total"]["difference_usd"]))
    remaining = _relative(pairs[0]["concentration"]["without_top3"])
    legacy = "tied_months" not in pairs[0]["concentration"]
    note = ("Original receipt. The displayed counts correct rounding in the stored win totals. "
            "Use the revised study for the corrected classification." if legacy else
            "Ties include monthly log differences within 10⁻⁴⁰ of zero to absorb rounding in the account balances.")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    base-uri 'none'; form-action 'none'"><title>Forecast diagnostics · QuantLab</title>
    <style>{style}
    section{{margin-bottom:16px}}.pair{{display:grid;gap:16px;grid-template-columns:1fr 1fr}}
    .year{{display:grid;grid-template-columns:44px 1fr 94px;align-items:center;font-size:13px;min-height:25px}}
    .year b{{text-align:right}}.axis{{height:20px;position:relative}}
    .axis:after{{content:"";position:absolute;left:50%;height:100%;border-left:1px solid var(--dim)}}
    .axis i{{height:10px;position:absolute;top:5px}}.gain{{left:50%;background:var(--a)}}
    .loss{{right:50%;background:var(--b)}}tbody tr:first-child td{{font:inherit}}
    details{{margin-top:15px}}details .metrics{{max-height:370px;margin-top:12px}}
    thead th{{position:sticky;top:0;background:var(--paper)}}th,td{{padding:9px 6px}}
    p{{max-width:950px}}@media(max-width:900px){{.pair{{display:block}}th,td{{padding:8px 4px}}
    tr th:first-child{{position:sticky;left:0;background:var(--paper);z-index:1}}thead tr th:first-child{{z-index:2}}}}
    </style></head><body><header><div><strong>QuantLab</strong><span>Forecast diagnostics</span>
    <small>Exploratory</small></div></header><main>
    <div class="period">SPY / BIL · 2017–2025<span>Retrospective follow-up</span></div>
    <h1>Did a few months decide the result?</h1>
    <p class="intro">At 5 bp, recent weighting ended <b>{gap}</b> relative to equal weighting on $10,000.
    Excluding up to three months with the largest positive differences leaves <b>{remaining}</b> relative growth.</p>
    <section><h2>How much of the difference survives?</h2>
    <p>Relative growth divides recent weighting’s final wealth by equal weighting’s and subtracts one.
    The best months can differ by cost. Each omission drops the same dates from both accounts
    and keeps all later holdings and signals fixed.</p>
    {table}<p class="caption">We chose these checks after seeing P22. The omitted months were selected in hindsight.
    The result adds no independent observations and grants no approval for paper or live trading.</p></section>
    <div class="pair">{''.join(_chart(p) for p in pairs)}</div>
    <h2>Which months mattered?</h2><p class="caption">{note}</p>
    <div class="pair">{''.join(_comparison(p) for p in pairs)}</div>
    <section><h2>How sensitive is the result to the sample?</h2>
    <p>Error uses 107 complete forecast windows. A negative change in mean absolute error favors recent weighting.
    Growth uses 108 calendar months including entry costs. Positive annualized relative growth favors recent weighting.</p>
    <p>When the middle 95% includes zero, the resamples do not consistently favor one method.</p>
    {_ranges(series)}
    <p class="caption">Each row resamples paired differences 5,000 times in contiguous blocks that can wrap from
    the end to the start. The middle 95% describes these resamples. Favorable counts improvements beyond rounding ties.
    These shares cannot tell us the chance of future success.</p></section>
    <section><details><summary>Sources and limitations</summary><ul>{warnings}</ul><dl>{provenance}</dl></details>
    </section></main></body></html>"""
