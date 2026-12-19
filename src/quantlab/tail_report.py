"""Offline P33 paired loss comparison."""

from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab import resilience_study
from quantlab.downside_report import _label
from quantlab.forecast_report import _pct, _pp, _table
from quantlab.historian import require
from quantlab.codec import digest, json_bytes


def render(packet):
    policy = packet["result"]["policy"]
    cases = packet["result"]["scenarios"]
    design = resilience_study.design()
    blocks = ("63", "126", "252")
    names = ["spy_80", "bills_40", "equal", *design, *("matched_"+k for k in design)]
    require(packet["research_authorized"] is policy["prospective_approved"] is policy["research_authorized"] is False
            and policy["retrospective"] is True and policy["benchmarks"] == design
            and cases.keys() == set(blocks), "Incomplete tail comparison")
    require(policy["blocks"] == [63,126,252] and policy["draws"] == 2000 and policy["tail_count"] == 100
            and policy["threshold"] == 30, "Unexpected report parameters")
    panels = []
    for b in blocks:
        scores, pairs = cases[b]["accounts"], cases[b]["pairs"]
        require(scores.keys() == set(names) and pairs.keys() == design.keys(), "Missing tail accounts")
        rows, gaps = [], []
        for k in names:
            a = scores[k]
            require(0 <= D(a["freq30"]) <= 1 and D(a["freq30"]) == D(a["frequencies"]["30"])
                    and 0 <= D(a["median"]) <= D(a["p95"]) <= D(a["tail_mean"]) <= 1, "Invalid severity")
            hits = D(a["freq30"])
            require(hits*2000 == int(hits*2000) and abs(D(a["mc_se"])-(hits*(1-hits)/2000).sqrt()) <= D("1e-12"),
                    "Invalid simulation error")
            rows.append((_label(k), _pct(a["freq30"]), _pp(a["mc_se"]), _pct(a["median"]),
                         _pct(a["p95"]), _pct(a["tail_mean"])))
        for k, fixed in design.items():
            require(pairs[k].keys() == {fixed, "matched_"+k}, "Missing paired control")
            for c in (fixed, "matched_"+k):
                g = pairs[k][c]
                require(0 <= D(g["win"]) <= 1-D(g["tie"]) <= 1
                        and -1 <= D(g["p05"]) <= D(g["median"]) <= D(g["p95"]) <= 1, "Invalid gaps")
                gaps.append((_label(k), _label(c), _pct(g["win"]), _pct(g["tie"]),
                             *(_pp(g[x], True) for x in ("p05", "median", "p95", "tail_mean"))))
        first = _table("Severity "+b, ["Account","≥30%","MC error","Median","95th","Worst 100 mean"], rows)
        second = _table("Pairs "+b, ["Rule","Control","Smaller loss","Tied","5th","Median","95th",
                                     "Control worst 100"], gaps)
        panels.append(f"<details><summary>{b} sessions per block</summary><h2>Maximum loss</h2>{first}"
                      f"<h2>Control loss minus rule loss</h2>{second}</details>")
    overview = _table("Sensitivity", ["Account", *[b+" sessions" for b in blocks]],
                      [(_label(k), *(_pct(cases[b]["accounts"][k]["freq30"]) for b in blocks)) for k in names[:12]])
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Loss sensitivity · QuantLab</title><style>{css}
    summary{{padding:16px 0;font-weight:bold;cursor:pointer}}p{{max-width:820px;color:var(--dim)}}
    code{{overflow-wrap:anywhere}}tbody th{{position:sticky;left:0;background:var(--paper)}}
    tbody tr:first-child td{{font:inherit}}details{{border-bottom:1px solid var(--line)}}</style></head>
    <body><header><strong>QuantLab</strong><span>Loss sensitivity</span><small>Exploratory</small></header>
    <main><div class="period">2008–2025<span>Monthly · 5 bp per traded dollar</span></div>
    <h1>How often did losses reach 30%?</h1>
    <p>Each column uses 2,000 simulated histories. Longer blocks keep longer stretches of returns together.
    Only accounts within a column share draws. Stars mark original settings. Equal weight reserves 20% for BIL.</p>
    {overview}<h2>Inspect paired comparisons</h2>
    <p>Positive gaps mean smaller rule losses in percentage points. The final column averages the gap on the
    control’s 100 worst paths, sharing cutoff ties. Matched controls use average holdings known only in hindsight.</p>
    <p>MC error is one simulation standard error for the 30% frequency. Historical uncertainty is larger in scope.
    These scenarios reuse surviving funds and realized costs without refitting signals. They are exploratory,
    with no forecast or approval for prospective use.</p>{"".join(panels)}
    <p>P32 <code>{escape(policy["downside_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
