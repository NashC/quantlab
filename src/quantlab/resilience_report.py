"""Offline robustness dashboard with fixed comparisons and expandable attribution."""

from decimal import Context, Decimal as D, localcontext
from html import escape
from pathlib import Path

from quantlab import resilience_study as study
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _money, _pct, _pp, _table
from quantlab.historian import require


def _summary(row):
    return _pct(row["cagr"]) + " / " + _pct(row["max_drawdown"])


def render(packet):
    result = packet["result"]
    require(packet["research_authorized"] is result["research_authorized"] is result["prospective_approved"] is False
            and result["retrospective"] is True and result["accounts"].keys() == result["statistics"].keys()
            == study.design().keys(), "Incomplete robustness evidence")
    with localcontext(Context(prec=60)):
        scenarios, matches, evidence, details = [], [], [], []
        for name, benchmark in study.design().items():
            account = result["accounts"][name]
            cases = account["cases"]
            base, matched = cases["monthly"], cases["matched"]
            label = name.replace("_", " · ").title() + (" ★" if name in study.PRIMARY else "")
            require(account["benchmark"] == benchmark and D(account["max_exposure_error"]) <= D("1e-10"),
                    "Unmatched comparator")
            scenarios.append((label, *(_summary(cases[s]) for s in study.SCENARIOS)))
            matches.append((label, _summary(base), _summary(matched),
                            _pp(D(base["cagr"])-D(matched["cagr"]), True),
                            _pp(D(matched["max_drawdown"])-D(base["max_drawdown"]), True),
                            _money(base["cost_usd"]), _pct(base["turnover"])))
            stats = result["statistics"][name]
            control = result["controls"][benchmark]
            gap = (D(base["ending_wealth_usd"]) / D(control["ending_wealth_usd"])).ln()/18
            require(D(stats["low"]) <= D(stats["high"]) and 0 <= D(stats["adjusted_p"]) <= 1,
                    "Invalid statistical comparison")
            omitted = stats["omissions"]
            require(set(omitted) == {str(y) for y in range(2008, 2026)} | {"2008–2009"}, "Missing omission")
            evidence.append((label, "Equal weight" if benchmark == "equal" else "SPY/BIL 60/40", _pct(gap),
                             _pct(stats["low"]) + " to " + _pct(stats["high"]), f'{D(stats["adjusted_p"]):.4f}',
                             *(_pct(omitted[y]) for y in ("2008–2009", "2020", "2022"))))
            years = _table("Omissions " + label, ["Removed", "Annual log gap"],
                           [(y, _pct(v)) for y, v in sorted(omitted.items())])
            funds = _table("Exposure " + label, ["ETF", "Mean held", "Matched reset"],
                           [(s, _pct(v), _pct(account["matched_targets"][s]))
                            for s, v in sorted(account["mean_weights"].items())])
            details.append(f"<details><summary>{label}</summary><div class='grid'>{years}{funds}</div></details>")
    tests = _table("Execution sensitivity", ["Rule", "5 bp", "15 bp", "30 bp", "Extra day", "Quarterly"], scenarios)
    exposure = _table("Exposure comparison", ["Rule", "Actual", "Matched", "CAGR gap", "Loss relief",
                                             "Actual costs", "Turnover"], matches)
    stats_table = _table("Uncertainty", ["Rule", "Control", "Log gap", "95% interval", "Holm p",
                                        "Omit 2008–09", "Omit 2020", "Omit 2022"], evidence)
    notes = {f"{s} · {w}" for screen in result["screens"].values()
             for s, row in screen["instruments"].items() for w in row["warnings"]}
    warnings = "".join(f"<li>{escape(w)}</li>" for w in sorted(notes))
    style = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Robustness · QuantLab</title><style>{style}
    section{{margin-bottom:18px}}p{{max-width:860px;color:var(--dim)}}th,td{{padding:10px 7px}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}
    .metrics,details{{margin:12px 0}}summary{{padding:6px 0}}code{{overflow-wrap:anywhere}}
    </style></head><body><header><div><strong>QuantLab</strong><span>Robustness</span>
    <small>Exploratory</small></div></header><main>
    <div class="period">2008–2025<span>12 ETFs · 9 settings · 56 accounts</span></div>
    <h1>How sensitive were the strategies?</h1>
    <p>★ marks the primary P30 settings. Numbers beside rules count trading sessions.
    Each account starts with $10,000. The first two tables pair annualized return with maximum drawdown.</p>
    <section><h2>Trading costs and timing</h2><p>Each cell shows return / drawdown. Extra day shifts monthly
    resets one more trading close after the common entry. Quarterly trades only in January, April, July and October.
    Both use 5 bp. The first three columns reset monthly.</p>{tests}</section>
    <section><h2>How much did timing matter?</h2><p>Each monthly 5 bp strategy is compared with a constant mix
    fitted to its average holdings over all 18 years. This hindsight comparison cannot be traded prospectively.
    Positive gaps mean more growth or a smaller loss for the rule. Turnover is cumulative.</p>{exposure}</section>
    <section><h2>Evidence against fixed controls</h2>
    <p>Annual log gaps compare each monthly 5 bp rule with monthly 60% SPY and 40% BIL or, for relative momentum,
    80% equally divided among eleven funds and 20% BIL. These gaps use continuous compounding and differ from CAGR gaps.
    Omissions remove realized months without recalculating positions.</p>{stats_table}
    <p>Pointwise intervals use 4,000 paired samples of six-month circular blocks. Two-sided Holm p-values cover
    the nine settings only. Earlier research choices, surviving funds and changes in market conditions limit inference.</p>
    <h3>Inspect each rule’s omissions and holdings</h3>{''.join(details)}</section>
    <section><details><summary>Data warnings and receipts</summary><ul>{warnings}</ul>
    <p>P31 result <code>{digest(json_bytes(packet))}</code></p><p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>P30 result <code>{escape(result["dynamic_sha256"])}</code></p></details></section>
    </main></body></html>"""
