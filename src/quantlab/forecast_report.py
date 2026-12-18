"""Offline P22 forecast accuracy, realized trading outcomes and receipt identities."""

from decimal import Context, Decimal as D, localcontext
from html import escape
from math import prod
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.historian import require

_NAMES = {"baseline": "Equal weight", "ewma": "Recent weight", "passive": "Passive 80/20"}


def _pct(value):
    return f"{D(value):.2%}"


def _pp(value, signed=False):
    value = D(value) * 100
    if value and abs(value) < D("0.005"):
        return ("−" if value < 0 else "+" if signed else "") + "<0.01 pp"
    if not value:
        return "0.00 pp"
    return (f"{value:+.2f}" if signed else f"{value:.2f}") + " pp"


def _money(value):
    return f"${D(value):,.2f}"


def _signed_cash(value):
    return ("−" if value < 0 else "+" if value else "") + _money(abs(value))


def _omissions(rows):
    """Delete one calendar return from each existing path, with no model refit."""
    years = [str(y) for y in range(2017, 2026)]
    paths = {}
    for row in rows:
        folds = row["folds"]
        require([f["start"][:4] for f in folds] == years
                and [f["through"][:4] for f in folds] == years, "Missing calendar return")
        factors = [1 + D(f["total_return"]) for f in folds]
        require(all(x > 0 for x in factors)
                and abs(10000 * prod(factors) - D(row["summary"]["ending_wealth_usd"])) < D("1e-30"),
                "Calendar returns do not reproduce ending wealth")
        key = (row["key"], row["slippage_bp"])
        require(key not in paths and row["fee_bp"] == "5", "Duplicate or mispriced portfolio")
        paths[key] = factors
    require(set(paths) == {(k, s) for k in _NAMES for s in ("0", "10")}, "Missing forecast portfolio")

    def gap(i, slip):
        def ending(method):
            return 10000 * prod(x for j, x in enumerate(paths[method, slip]) if j != i)
        return ending("ewma") - ending("baseline")

    return [(year, paths["ewma", "0"][i] - paths["baseline", "0"][i], gap(i, "0"), gap(i, "10"))
            for i, year in enumerate(years)]


def _sensitivity(rows):
    omitted = _omissions(rows)
    year, _, low, stress = min(omitted, key=lambda item: item[2])
    detail = _table("Portfolio year omissions", ("Omit year", "Gap at 5 bp", "Gap at 15 bp", "Year’s return gap at 5 bp"),
                    [(y, _signed_cash(a), _signed_cash(b), _pp(change, True)) for y, change, a, b in omitted])
    return f"""<section class="notes" id="sensitivity"><h2>How much does one year matter?</h2>
    <p>The smallest remaining wealth gap at 5 bp occurs when omitting <b>{year}</b>.
    With that year removed, recent weighting minus equal weighting is <b>{_signed_cash(low)}</b> at 5 bp
    and <b>{_signed_cash(stress)}</b> at 15 bp.</p>
    <p class="caption">Added after the study. Each row compounds the other eight calendar returns from $10,000.
    It keeps the original forecasts and holdings. This diagnostic leaves the frozen checks unchanged.</p>
    <details><summary>Inspect all nine portfolio omissions</summary>{detail}</details></section>"""


def _table(title, labels, rows):
    cols = "".join(f'<th scope="col">{escape(label)}</th>' for label in labels)
    lines = []
    for first, *values in rows:
        cells = "".join(f"<td>{escape(str(v))}</td>" for v in values)
        lines.append(f'<tr><th scope="row">{escape(first)}</th>{cells}</tr>')
    return f"""<div class="metrics" role="region" tabindex="0" aria-label="{escape(title)}">
    <table><thead><tr>{cols}</tr></thead><tbody>{''.join(lines)}</tbody></table></div>"""


def _years(accuracy):
    years = accuracy["by_fill_year"]
    scale = max(abs(D(s["mae_diff"])) for s in years.values()) or D(1)
    bars = []
    for year, s in sorted(years.items()):
        gap = D(s["mae_diff"])
        side = "better" if gap < 0 else "worse"
        size = 50 * abs(gap) / scale
        bars.append(f"""<div class="year"><b>{escape(year)}</b>
        <div class="axis" aria-hidden="true"><span class="{side}" style="width:{size:.5f}%"></span></div>
        <strong>{_pp(gap, True)}</strong></div>""")
    return "".join(bars)


def _accounts(rows, extra):
    ordered = {r["key"]: r for r in rows if r["slippage_bp"] == extra}
    fee = 5 + int(extra)
    data = []
    for key, name in _NAMES.items():
        s = ordered[key]["summary"]
        data.append((name, _money(s["ending_wealth_usd"]), _pct(-D(s["max_drawdown"])),
                     _pct(s["mean_spy_weight"]), _pct(s["spy_sleeve_vol"]), _pct(s["turnover"]),
                     _money(s["cost_usd"])))
    table = _table(f"Trading at {fee} bp", ("Portfolio", "Final wealth", "Drawdown", "Mean SPY",
                   "SPY risk", "Turnover", "Trading costs"), data)
    annual = []
    for key, name in _NAMES.items():
        for fold in ordered[key]["folds"]:
            annual.append((fold["start"][:4], name, _pct(fold["total_return"]), _pct(-D(fold["max_drawdown"])),
                           _pct(fold["mean_spy_weight"]), _pct(fold["spy_sleeve_vol"]), _money(fold["cost_usd"])))
    detail = _table(f"Calendar years at {fee} bp", ("Year", "Portfolio", "Return", "Drawdown", "Mean SPY",
                    "SPY risk", "Costs"), sorted(annual))
    return f"""<section><h2>Trading at {fee} bp</h2>{table}
    <details><summary>Calendar years at {fee} bp</summary>{detail}</details></section>"""


def _windows(body):
    windows = {w["fill_date"]: w for w in body["accuracy"]["windows"]}
    data = []
    for p in body["predictions"]:
        w = windows.get(p["fill_date"])
        data.append((p["fill_date"], _pct(p["baseline_vol"]), _pct(p["ewma_vol"]),
                     _pct(w["realized_vol"]) if w else "Incomplete",
                     _pp(w["abs_error_diff"], True) if w else "—", _pct(p["baseline_weight"]),
                     _pct(p["ewma_weight"]), p["signal_date"], w["next_fill_date"] if w else "—"))
    return _table("Monthly forecasts", ("Fill", "Equal", "Recent", "Realized", "Error gap",
                  "Equal SPY", "Recent SPY", "Signal", "Through"), data)


def render(packet):
    with localcontext(Context(prec=65)):
        return _render(packet)


def _render(packet):
    body = packet["result"]
    require(packet["research_authorized"] is False and body["research_authorized"] is False
            and body["retrospective"] is True, "Expected a retrospective P22 receipt")
    acc = body["accuracy"]
    overall = acc["overall"]
    rows = body["accounts"]
    require(len(body["predictions"]) == acc["forecast_count"] == 108
            and len(acc["windows"]) == acc["completed_count"] == 107 and len(rows) == 6,
            "Incomplete forecast report")
    accounts = {r["key"]: r["summary"] for r in rows if r["slippage_bp"] == "0"}
    new, old = accounts["ewma"], accounts["baseline"]
    delta = D(new["ending_wealth_usd"]) - D(old["ending_wealth_usd"])
    dd = D(old["max_drawdown"]) - D(new["max_drawdown"])
    cash = _signed_cash(delta)
    verdict = "All six frozen checks passed" if body["review"]["all_passed"] else "Retain the simpler forecast"
    omitted = acc["leave_one_year_out"]
    count = sum(D(s["mae_diff"]) < 0 for s in omitted.values())
    annual = _table("Accuracy by fill year", ("Year", "Windows", "Equal MAE", "Recent MAE", "Gap without year"),
                    [(year, s["window_count"], _pp(s["baseline_mae"]), _pp(s["ewma_mae"]),
                      _pp(omitted[year]["mae_diff"], True)) for year, s in sorted(acc["by_fill_year"].items())])
    errors = _table("Full sample errors", ("Method", "MAE", "RMSE", "Wins"),
                    [(_NAMES[k], _pp(overall[k + "_mae"]), _pp(overall[k + "_rmse"]), overall[k + "_wins"])
                     for k in ("baseline", "ewma")])
    sources = "".join(f"<li>{escape(warning)}</li>" for warning in body["warnings"])
    hashes = [("Plan", packet["plan_sha256"]), ("Result", digest(json_bytes(packet))),
              ("P20 comparison", body["robustness_sha256"]), ("Volatility trial", body["volatility_sha256"]),
              ("P18 packet", body["source_sha256"])]
    hashes.extend((f'{_NAMES[r["key"]]} · {5 + int(r["slippage_bp"])} bp', r["ledger_sha256"]) for r in rows)
    provenance = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in hashes)
    style = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
    base-uri 'none'; form-action 'none'"><title>Volatility forecasts · QuantLab</title>
    <style>{style}
    section{{margin-bottom:16px}}.twocol,.cards{{display:grid;gap:16px;grid-template-columns:1fr 1fr}}
    .cards{{grid-template-columns:repeat(3,1fr)}}.cards section{{padding:17px 20px}}
    .cards strong{{display:block;font-size:clamp(20px,2.3vw,32px);letter-spacing:-.04em}}
    .year{{display:grid;grid-template-columns:42px 1fr 92px;align-items:center;font-size:13px;min-height:26px}}
    .year strong{{text-align:right}}.axis{{height:20px;position:relative}}
    .axis:after{{content:"";position:absolute;left:50%;height:100%;border-left:1px solid var(--dim)}}
    .axis span{{height:10px;position:absolute;top:5px}}.better{{right:50%;background:var(--a)}}
    .worse{{left:50%;background:var(--b)}}.legend{{display:flex;justify-content:space-between;font-size:12px}}
    .legend b:first-child{{color:var(--a)}}.legend b:last-child{{color:var(--b)}}.notes p{{max-width:940px}}
    tbody tr:first-child td{{font:inherit}}details{{margin-top:15px}}details .metrics{{max-height:370px;margin-top:12px}}
    thead th{{position:sticky;top:0;background:var(--paper)}}th,td{{padding:10px 6px}}
    @media(max-width:850px){{.twocol,.cards{{display:block}}.cards section{{display:flex;align-items:center;
    justify-content:space-between;gap:8px;padding:12px;margin-bottom:9px}}.cards strong{{white-space:nowrap}}
    th,td{{padding:8px 4px}}tr th:first-child{{position:sticky;left:0;background:var(--paper);z-index:1}}
    thead tr th:first-child{{z-index:2}}}}
    </style></head><body><header><div><strong>QuantLab</strong><span>Forecast research</span>
    <small>Exploratory</small></div></header><main>
    <div class="period">SPY / BIL · 2017–2025<span>Previously seen history</span></div>
    <h1>Does recent data deserve more weight?</h1>
    <p class="intro">Both methods use 63 daily returns. One treats every day equally. The other gives each
    earlier day 94% of the weight of the day after it. The gaps below show recent weighting minus equal weighting.</p>
    <div class="cards"><section>Mean absolute error gap<strong>{_pp(overall['mae_diff'], True)}</strong></section>
    <section>Wealth gap · 5 bp<strong>{cash}</strong></section>
    <section>Drawdown relief · 5 bp<strong>{_pp(dd, True)}</strong></section></div>
    <div class="twocol"><section><h2>Forecast error by fill year</h2>
    <p class="caption">A negative gap means smaller average errors with recent weighting.</p>
    <div class="legend"><b>← Recent more accurate</b><b>Equal more accurate →</b></div>
    <div id="years">{_years(acc)}</div></section>
    <section><h2>Accuracy over {acc['completed_count']} windows</h2>{errors}
    <p class="caption">MAE is mean absolute error. RMSE gives large errors more weight. Both use percentage
    points (pp) of annualized volatility. Tied windows · {overall['ties']}.</p>
    <p>Recent weighting had lower MAE in <b>{count} of {len(omitted)}</b> checks that omitted one fill year.</p>
    <details><summary>Inspect year omissions</summary>{annual}</details></section></div>
    <section class="notes"><h2>{verdict}</h2>
    <p>To justify further study, recent weighting must reduce mean absolute error overall and after each
    fill-year omission. It must also preserve or improve final wealth and maximum drawdown at both cost levels.
    Positive drawdown relief means a smaller peak-to-trough loss.</p>
    <p>These checks compare the two forecasts. The passive portfolio is a separate benchmark.
    None of these years was held back for prospective testing.</p></section>
    {_accounts(rows, '0')}{_accounts(rows, '10')}
    {_sensitivity(rows)}
    <section class="notes"><h2>How the comparison works</h2>
    <p>Each $10,000 portfolio trades at the next close after month end. Both rules target 10% SPY risk,
    capped at 80% SPY with BIL holding the balance. Passive buys 80/20 once. SPY risk measures annualized
    volatility of the daily contribution from SPY. Turnover counts both trade legs including entry.</p>
    <p>Each forecast is scored from just after its fill through the next fill close. The last fill on
    {escape(acc['excluded_fill_date'])} contributes to portfolio results only. Annual forecasts group by
    fill year. Portfolio returns use calendar years and carry holdings forward.</p>
    <details><summary>Review all 108 monthly forecasts and targets</summary>{_windows(body)}</details>
    <details><summary>Data limitations and verification hashes</summary><ul>{sources}</ul><dl>{provenance}</dl></details>
    </section><footer>Private historical comparison · No prospective approval or trading authority</footer>
    </main></body></html>"""
