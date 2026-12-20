"""P50 offline comparisons of missed resets and subsequent decisions."""
from decimal import Decimal as D
from html import escape
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.forecast_report import _table
from quantlab.general_gaps import FULL
from quantlab.historian import require
from quantlab.missed_metrics import summarize


def render(packet):
    body = packet["result"]
    p, groups = body["policy"], body["groups"]
    require(packet["research_authorized"] is p["research_authorized"] is p["prospective_approved"]
            is p["other_decisions_fixed"] is False and p["retrospective"] is p["keep_warmup"] is True
            and p["threshold_pct"] == 20 and p["order_cost_bp"] == 5 and p["lags"] == [0,1,5]
            and p["next_review"] == "monthly" and (p["start"],p["end"]) == (2011,2025)
            and groups.keys() == {"bonds","global"}, "Unexpected P50 scope")
    impact, ranges, focus = [], [], []
    for group in ("bonds","global"):
        require(groups[group].keys() == {"0","1","5"}, "Incomplete delay grid")
        for lag in ("0","1","5"):
            c = groups[group][lag]
            schedules = {day:set(v) for day,v in c["scenarios"].items()}
            require(sorted(set(c["selected"])) == c["selected"] and all(sorted(v) == c["scenarios"][d] for d,v in schedules.items())
                    and set(c["checks"]) == ({c["stats"]["low"], c["stats"]["high"], "2022-02-01"} & schedules.keys()),
                    "Invalid decisions or missing ledger checks")
            paths, control = c["paths"], c["control"]
            stats = summarize(set(c["selected"]), schedules, paths, control)
            require(stats == c["stats"], "Changed missed reset metrics")
            name = group.title()
            impact.append((name,lag,stats["total"],stats["fixed_ahead"],stats["ahead"],
                           stats["changed"],stats["rejoined"]))
            benchmark = D(control["monthly"]["periods"][FULL]["cagr"])
            def gap(row):
                return f'{100*(D(row["cagr"])-benchmark):+.3f}'
            low, high = stats["low"], stats["high"]
            ranges.append((name,lag,gap(control["baseline"]["periods"][FULL]),gap(paths[low]),
                           low,gap(paths[high]),high))
            day = "2022-02-01"
            if group == "bonds" and day in paths:
                later = sorted(d for d in schedules[day] if d > day)
                focus.append((lag,gap(control["omissions"][day]),gap(paths[day]),
                              later[0] if later else "None",f'{D(paths[day]["max_drawdown"]):.3%}'))
    counts = _table("Counts", ["Basket","Lag","Tests","Fixed ahead","Revised ahead","Changed later","Rejoined"], impact)
    spread = _table("Ranges", ["Basket","Lag","No miss","Lowest","Missed date","Highest","Missed date"], ranges)
    example = _table("February", ["Lag","Fixed gap","Revised gap","Next decision to trade","Drawdown"], focus)
    css = Path(__file__).with_name("explore_workspace.css").read_text()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Missed resets · QuantLab</title><style>{css}
    code{{overflow-wrap:anywhere}}p{{max-width:820px;color:var(--dim)}}section{{margin-bottom:2rem}}
    tbody th{{position:sticky;left:0;background:var(--paper)}}tbody tr:first-child td{{font:inherit}}</style></head>
    <body><header><strong>QuantLab</strong><span>Missed resets</span><small>Exploratory</small></header>
    <main><div class="period">2011–2025<span>Two baskets</span></div>
    <h1>Does the next review repair a missed reset?</h1>
    <p>Each test skips one selected trade. At the next monthly review, the 20% rule uses actual
    simulated holdings. Lag is the number of trading sessions between the scheduled and modeled closes.</p>
    <h2>How often did the threshold rule beat monthly resets?</h2>
    <p>Fixed keeps later decisions unchanged. Revised calculates them again.
    Changed later counts tests with any subsequent change. Rejoined counts a later shared reset.
    Equal weights at that point can still leave different wealth.</p>{counts}
    <h2>February 1, 2022 bond decision</h2>
    <p>P49 identified this date after reviewing the history. Gaps are annualized growth differences
    in percentage points against monthly resets with the same lag. Positive favors the threshold.</p>{example}
    <h2>Range of revised growth gaps</h2>
    <p>No miss shows the original threshold rule. The extremes identify the decision omitted.
    Tests share the same historical returns. They do not estimate the probability of success.
    Costs assume 5 bp per dollar traded. Each path keeps its 2008–2010 warmup.</p>{spread}
    <p>P49 <code>{escape(p["influence_sha256"])}</code></p>
    <p>Plan <code>{escape(packet["plan_sha256"])}</code></p>
    <p>Result <code>{digest(json_bytes(packet))}</code></p></main></body></html>"""
