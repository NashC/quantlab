"""Offline matched EODHD comparison. Reuse only the reviewed eight-symbol input."""
import argparse
from decimal import Context, Decimal, localcontext
from html import escape
from time import perf_counter

from quantlab import explore_studies as store, explore_studio, explore_variants
from quantlab import stock_multiyear as engine
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.lineage import _provenance

PANEL = "301aae4874f4189a68f7840fee9632e7571b546d0fa074b3d7f022225c25717a"
LABELS = {"matched_equal": "Equal weight", "ranked": "Momentum", "matched_spy": "SPY"}


def _inputs(folder, rebuild):
    path = folder / (PANEL + ".json")
    if rebuild or not path.exists():
        # Match the existing panel's Decimal serialization, including trailing zeros.
        # The account engine independently sets 80-digit arithmetic.
        with localcontext(Context(prec=28)):
            data = engine.panel()
        require(digest(json_bytes(data)) == PANEL, "Archive differs from reviewed EODHD data")
        store._put(folder, data)
    data = store._get(folder, PANEL)
    for field in ("prices", "adjusted", "dollars"):
        data[field] = {s:list(map(Decimal, data[field][s])) for s in engine.CODES}
    return data


def run(folder, settings=None, *, replay=None, rebuild=False):
    require((settings is None) != (replay is None), "Choose a comparison or a replay")
    revision = _provenance()
    require(not revision["dirty"], "Run from a clean revision")
    if replay is not None:
        saved = store._get(folder, replay)
        require(saved["revision"] == revision and saved["panel"] == PANEL,
                "Use the recorded revision and input panel")
        settings = saved["settings"]
        require(not rebuild and (folder / (PANEL + ".json")).is_file(),
                "Restore the pinned inputs before replay")
    data = _inputs(folder, rebuild)
    with localcontext(Context(prec=80)):
        result = engine.compare(data, **settings)
    accounts = {k:result[k] for k in LABELS}
    base = accounts["matched_equal"]
    dates = data["days"]
    dates = dates[dates.index(base["first_decision"]):dates.index(base["last_session"])+1]
    for a in accounts.values():
        require(len(a["marks"]) == len(dates) and a["marks"][0] == Decimal(10000)
                and a["first_decision"] == dates[0] and a["first_purchase_session"] == dates[1]
                and a["last_session"] == dates[-1], "Unmatched comparison")
        with localcontext(Context(prec=80)):
            marks = a["marks"]
            peak = marks[0]
            drawdown = Decimal(0)
            for mark in marks:
                peak = max(peak, mark)
                drawdown = min(drawdown, mark / peak - 1)
            claims = sum(c["amount"] for c in a["receivables"])
            require(marks[-1] == a["ending_nav"] == a["ending_cash"] + claims
                    and a["net_return"] == marks[-1] / marks[0] - 1
                    and a["drawdown"] == drawdown
                    and a["fees"] == sum(f["fee"] for f in a["fills"])
                    and a["fills"][-1]["execution"] == dates[-1]
                    and not a["fills"][-1]["target"], "Inconsistent comparison ledger")
    require(_provenance() == revision, "Code changed during comparison")
    packet = dict(schema=1, revision=revision, panel=PANEL, settings=result["settings"],
                  dates=dates, accounts=accounts, research_authorized=False)
    raw = json_bytes(packet)
    if replay is not None:
        require(digest(raw) == replay and json_bytes(saved) == raw, "Replay differs")
        key = replay
    else:
        key = store._put(folder, packet)
    return key, packet


def _chart(accounts):
    import math
    values = [float(x) for a in accounts.values() for x in a["marks"]]
    lo, hi = math.floor(min(values)/500)*500, math.ceil(max(values)/500)*500
    hi = max(hi, lo+500)
    svg = ['<svg viewBox="0 0 800 300" role="img" aria-label="Daily account values in dollars">']
    for i in range(5):
        y = 16+66*i
        svg.append(f'<path d="M86 {y}H796" stroke="#d8dfda"/><text x="0" y="{y+5}">'
                   f'${hi-(hi-lo)*i/4:,.0f}</text>')
    for k,color,dash in zip(LABELS, ("#067263","#ae442b","#485282"), ("none","7 3","2 4")):
        series = accounts[k]["marks"]
        points = " ".join(f"{86+710*i/(len(series)-1):.2f},{16+264*(hi-float(x))/(hi-lo):.2f}"
                          for i,x in enumerate(series))
        svg.append(f'<polyline stroke="{color}" stroke-width="2.5" stroke-dasharray="{dash}" '
                   f'fill="none" points="{points}"><title>{LABELS[k]}</title></polyline>')
    return "".join(svg)+"</svg>"


def summary(packet):
    a = packet["accounts"]
    b,s = a["matched_equal"],a["ranked"]
    return (f'Momentum minus equal weight at liquidation: '
            f'{s["ending_nav"]-b["ending_nav"]:+,.2f} USD · '
            f'{100*(s["net_return"]-b["net_return"]):+.2f} percentage points')


def render(key, packet):
    a, settings, dates = packet["accounts"], packet["settings"], packet["dates"]
    symbols = settings.get("scope",{}).get("symbols",engine.NAMES)
    rows = []
    for name,label in LABELS.items():
        row = a[name]
        pending = sum(c["amount"] for c in row["receivables"])
        rows.append(f'<tr><th>{label}</th><td>${row["ending_nav"]:,.2f}</td>'
                    f'<td>{row["net_return"]:+.2%}</td><td>{row["drawdown"]:.2%}</td>'
                    f'<td>${row["fees"]:,.2f}</td><td>${pending:,.2f}</td></tr>')
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Equal weight vs momentum · QuantLab</title>
<style>
body{{font:16px/1.55 system-ui;color:#182e30;background:#f8faf7;margin:4vw auto;padding:0 4vw;max-width:900px}}
h1{{font-size:clamp(1.7rem,5vw,3rem);line-height:1.12;letter-spacing:-.04em;margin:.4em 0}}
small{{font-weight:700;letter-spacing:.08em;color:#067263}}b{{display:block;margin:1em 0}}
svg{{width:100%;display:block}}text{{fill:#465352;font-size:15px}}
div{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
th,td{{padding:.6rem .45rem;text-align:right;white-space:nowrap;border-bottom:1px solid #d8dfda}}
th:first-child{{text-align:left}}tbody tr:nth-child(1) th{{color:#067263}}
tbody tr:nth-child(2) th{{color:#ae442b}}tbody tr:nth-child(3) th{{color:#485282}}
footer{{overflow-wrap:anywhere;font-size:.85rem}}span{{display:flex;justify-content:space-between}}
</style><main><small>QUANTLAB · EXPLORATORY · EODHD</small><h1>Equal weight vs momentum</h1>
<p>$10,000 per account · {len(dates)} closes · First execution session {dates[1]}</p>
<b>{escape(summary(packet))}</b>{_chart(a)}<span>{dates[0]}<i>{dates[-1]}</i></span>
<div><table><thead><tr><th>Portfolio</th><th>Final value</th><th>Net return</th><th>Drawdown</th>
<th>Fees</th><th>Unpaid</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
<p>Basket · {escape(", ".join(symbols))}</p>
<p>The solid line represents the whole basket at equal weights after each reset.
The dashed line holds up to {settings["top"]} leaders by {settings["lookback"]}-session total return
with average daily trading value of at least ${settings["minimum"]:,}. With no qualifying stocks, momentum holds cash. Both reset every {settings["interval"]}
sessions at the next close. The dotted line holds SPY. All pay {settings["fee_bp"]} bp per side,
including liquidation. Final value includes earned dividends awaiting payment.</p>
<p>Retrospective sample of 2023 index additions. Results depend on the selected names and period.</p>
<footer>Revision {packet["revision"]["commit"]}<br>Input {PANEL}<br>Receipt {key}</footer></main></html>"""


def main():
    start = perf_counter()
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    engine.add_settings(parser)
    parser.add_argument("--replay", metavar="RECEIPT")
    parser.add_argument("--rebuild", action="store_true", help="Recheck original local archive")
    args = vars(parser.parse_args())
    replay, rebuild = args.pop("replay"), args.pop("rebuild")
    if replay is not None:
        import sys
        require(len(sys.argv)==3 and sys.argv[1]=="--replay", "Replay takes only a receipt")
    root = explore_studio.prepare_root(explore_studio.DEFAULT_ROOT)
    folder = explore_variants._folder(root/"laptop-comparisons",create=True)
    with localcontext() as ctx:
        ctx.prec = 80
        key, packet = run(folder,None if replay is not None else engine.settings_for_panel(args),
                          replay=replay,rebuild=rebuild)
        report = folder/(key+".html")
        store._replace(report,render(key,packet).encode())
        print(summary(packet))
        for k,label in LABELS.items():
            a = packet["accounts"][k]
            print(f'{label:14} ${a["ending_nav"]:,.2f}   {a["net_return"]:+.2%}   DD {a["drawdown"]:.2%}   fees ${a["fees"]:.2f}')
        print("Reproduced" if replay else "Saved",key)
        print(report)
        print(f"Comparison and report {perf_counter()-start:.3f} s")


if __name__ == "__main__":
    main()
