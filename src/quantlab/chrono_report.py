"""Private P35 chronological comparison."""

from decimal import Decimal
from html import escape
from pathlib import Path

from quantlab.chrono_select import CANDIDATES
from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _pct, _table
from quantlab.historian import require

LABELS = {"adaptive":"Annual switch","blend":"Fixed blend","equal":"Diversified",
          **{n:n.split("_")[1]+" only" for n in CANDIDATES}}
WINDOWS = [f"{y}–{y+2}" for y in range(2011,2026,3)]


def render(packet):
    body = packet["result"]
    policy = body["policy"]
    require(packet["research_authorized"] is policy["research_authorized"] is policy["prospective_approved"] is False
            and policy["retrospective"] is True and body["cases"].keys() == {"monthly","cost15","delay"},
            "Invalid P35 report")
    panels = []
    for key,title in (("monthly","Monthly · 5 bp"),("cost15","Monthly · 15 bp"),("delay","Delayed · 5 bp")):
        case = body["cases"][key]
        require(case["accounts"].keys() == LABELS.keys() and len(case["choices"]) == 15, "Incomplete P35 case")
        rows, windows, choices = [], [], []
        for name,label in LABELS.items():
            periods = case["accounts"][name]["periods"]
            full = periods["2011–2025"]
            rows.append((label,*(_pct(full[k]) for k in ("cagr","max_drawdown","turnover","total_return"))))
            windows.append((label,*(_pct(periods[w]["cagr"])+" / "+_pct(periods[w]["max_drawdown"]) for w in WINDOWS)))
        for year,c in enumerate(case["choices"],2011):
            require(c["year"] == year and c["through"][:4] == str(year-1) and c["start"][:4] == str(year-3)
                    and c["scores"].keys() == set(CANDIDATES)
                    and c["winner"] == max(CANDIDATES,key=lambda n: Decimal(c["scores"][n])),
                    "Invalid P35 decision")
            choices.append((str(year),c["start"],c["through"],LABELS[c["winner"]],*(_pct(c["scores"][n]) for n in CANDIDATES)))
        summary = _table(key, ["Portfolio","CAGR","Max loss","Turnover","Total return"], rows)
        periods = _table(key+" periods", ["Portfolio",*WINDOWS], windows)
        history = _table(key+" selections", ["Year","Training start","Through","Selected","105","126","147"],choices)
        panels.append(f"<section><h2>{title}</h2>{summary}{periods}<details>"
                      f"<summary>January selections and training returns</summary>{history}</details></section>")
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Chronological comparison · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Chronological comparison</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>15 annual decisions</span></div>
    <h1>Did switching lookbacks help?</h1>
    <p>Each January, use the lookback with the highest net return over the previous three calendar years.
    Exact ties favor the shortest. Each execution case uses its own costs and selection history.</p>
    <p>All accounts run continuously from 2008. The adaptive portfolio starts with the blend.
    Measurement begins at the final 2010 close. The first January trade includes switching costs.
    The delayed case shifts resets one close later.</p>
    <p>Each three-year window shows annualized growth / maximum loss from a local peak.
    Turnover is cumulative. Prior research used these dates, so this retrospective test cannot
    establish performance on unseen data.</p>{"".join(panels)}
    <p>P34 <code>{escape(policy["blend_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
