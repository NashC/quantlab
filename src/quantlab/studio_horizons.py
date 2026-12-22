"""Matched month-end horizons on a previously verified single portfolio."""
from decimal import Context, Decimal as D, localcontext

from quantlab import rotation_dates, rotation_report
from quantlab.forecast_report import _table
from quantlab.historian import require
from quantlab.research_engine import _amount


def analyze(result):
    """Use actual closing wealth at both ends. Never infer a pre-entry month-end."""
    policy = result["policy"]
    spec = policy["spec"]
    entry = rotation_dates.entry(spec)
    days = [d for d in rotation_dates.sessions(spec) if d >= entry]
    require(result["days"] == days and policy["entry"] == entry and policy["through"] == days[-1],
            "Different horizon calendar")
    ends = [i for i, d in enumerate(days) if i == len(days)-1 or d[:7] != days[i+1][:7]]
    accounts = result["accounts"]
    require(accounts.keys() == rotation_report.LABELS.keys(), "Missing horizon account")
    marks = {}
    for key, account in accounts.items():
        values = [_amount(v, computed=True) for v in account["wealth"]]
        require(len(values) == len(days) and min(values) > 0, "Invalid horizon wealth")
        marks[key] = [values[i] for i in ends]

    comparisons = []
    with localcontext(Context(prec=60)):
        for years in (1, 3, 5):
            width = 12*years
            for key in ("monthly", "benchmark"):
                row = dict(years=years, control=key, count=max(0,len(ends)-width))
                comparisons.append(row)
                if not row["count"]:
                    continue
                gaps = []
                for start in range(row["count"]):
                    end = start + width
                    excess = (marks["strategy"][end]/marks["strategy"][start]
                              - marks[key][end]/marks[key][start])
                    gaps.append(D(0) if abs(excess) <= D("1e-12") else excess)
                worst = gaps.index(min(gaps))
                row.update(wins=sum(x > 0 for x in gaps), ties=gaps.count(0),
                           losses=sum(x < 0 for x in gaps), worst=str(gaps[worst]),
                           start=days[ends[worst]], through=days[ends[worst+width]])
    return dict(comparisons=comparisons, retrospective=True, research_authorized=False)


def render(data):
    rows = []
    for item in data["comparisons"]:
        label = rotation_report.LABELS[item["control"]]
        counts = (str(item["years"]), label, item["count"])
        if item["count"]:
            rows.append((*counts, item["wins"], item["ties"], item["losses"],
                         f'{D(item["worst"])*100:+.2f}', item["start"], item["through"]))
        else:
            rows.append((*counts, "—","—","—","—","Insufficient history","—"))
    table = _table("Matched month-end comparisons", ["Years","Control","Windows","Wins","Ties",
                   "Losses","Worst gap (pp)","From close","To close"],rows)
    return """<section><h2>Rolling comparisons</h2>
<p>Strategy minus control in cumulative net return percentage points. Each window starts
and ends at a recorded month-end close, 12, 36 or 60 months apart. Positions carry forward.
Costs before or at the starting close are already reflected in starting wealth.</p>
<p>Overlapping windows reuse returns. Treat win counts as descriptive.
Gaps within 10⁻¹² in return units count as ties. Equal worst gaps show the earliest window.</p>""" + table + "</section>"
