"""P46.5 Offline pilot reach and evidence gaps."""
from collections import Counter
from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.historian import require
from quantlab.quote_plan_report import NAMES


def render(packet):
    result = packet["result"]
    p, stats, obs = result["policy"], result["portfolios"], result["observations"]
    supplied = packet["pages_sha256"] is not None
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"] is False
            and len(obs) == 54 and stats.keys() == NAMES.keys()
            and all((r["state"] == "UNQUERIED") != supplied for r in obs), "Invalid pilot evidence")
    matches = sum(r["state"] == "MATCHED" for r in obs)
    require((matches == 0) == (sum(row["matched"] for row in stats.values()) == 0),
            "Observation and order matches disagree")
    rows = []
    for name, label in NAMES.items():
        row = stats[name]
        gross, recent, subset, covered = (D(row[k]) for k in ("gross","since_2016","requested","covered"))
        require(0 <= covered <= subset <= recent <= gross and gross > 0
                and 0 <= row["matched"] <= min(matches, row["pilot"]) and row["pilot"] <= row["eligible"] <= row["orders"]
                and (row["half_spread_bp"] is None or 0 <= D(row["half_spread_bp"]) < 10000)
                and (row["half_spread_bp"] is None) == (row["matched"] == 0) == (covered == 0),
                "Invalid pilot exposure")
        cost = "—" if not row["matched"] else f'{D(row["half_spread_bp"]):.3f}'
        rows.append((label, row["orders"], f"{recent/gross:.1%}", row["pilot"], f"{subset/gross:.2%}",
                     row["matched"], f"{covered/gross:.2%}", cost))
    summary = _table("Portfolios", ["Portfolio","Orders","2016+ $","Pilot orders","Pilot $",
                                     "Matched","Matched $","Half spread bp"], rows)
    days = []
    for query in p["queries"]:
        day = query["asof"]
        items = [r for r in obs if r["session"] == day]
        require(len(items) == 27 and sorted(r["symbol"] for r in items) == query["symbols"].split(","),
                "Changed session coverage")
        counts = Counter(r["state"] for r in items)
        days.append((day, query["start"][11:], query["end"][11:],
                     ", ".join(f"{k.lower().replace('_',' ')} {v}" for k,v in sorted(counts.items()))))
    sessions = _table("Sessions", ["Session", "First UTC", "Last UTC", "Outcomes"], days)
    status = "Private pages supplied" if supplied else "No requests sent or pages supplied"
    count = sum(r["pilot"] for r in stats.values())
    total = sum(r["orders"] for r in stats.values())
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Quote pilot · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Quote pilot</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Two closes</span></div>
    <h1>{matches} of 54 ETF dates matched</h1>
    <p>{status}. The January and July windows cover {count:,} of {total:,} modeled orders.
    They test winter and summer closing times. They cannot establish typical trading costs.</p>
    <h2>Final minute before the close</h2>{sessions}
    <p>Each window excludes the close. Only a unique final quote with condition R, valid prices
    and positive sizes qualifies. The sample does not authenticate feed rights or broker fills.</p>
    <h2>Share of historical trading</h2>
    <p>Dollar shares use all modeled purchases and sales in each account from 2011 through 2025.
    The 2016+ column measures the potential reach of a source starting in 2016. Pilot columns
    show the two selected sessions. Matched columns require an eligible observation.</p>{summary}
    <p>Half spreads use matched dollars only. A dash means unknown. Returns remain unchanged.</p>
    <p>P45 <code>{escape(p["quote_plan_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
