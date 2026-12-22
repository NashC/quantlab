"""Check earlier and later starts on one authenticated US ETF pin, without ranking returns."""
from html import escape

from quantlab import explore, explore_inputs, rotation_dates, rotation_rules
from quantlab.historian import require


def analyze(bundle, spec, handoff_sha256=None):
    spec = rotation_rules.validate(spec)
    saved, end = rotation_dates.years(spec)
    symbols = sorted([*spec["symbols"], "BIL"])
    dataset, inputs = explore_inputs.read_bundle(bundle, handoff_sha256)
    histories = [h for h in dataset["histories"] if h["market"] == "US" and h["code"] in symbols]
    observed = {h["code"]:{r["session"] for r in h["prices"]} for h in histories}
    require(len(observed) == len(histories), "Duplicate strategy instrument")
    rows = []
    for year in range(2011, end + 1):
        candidate = dict(spec, start_year=year, end_year=end)
        days = rotation_dates.sessions(candidate)
        entry = rotation_dates.entry(candidate)
        expected = set(days)
        blockers, warnings = [], []
        for symbol in symbols:
            if symbol not in observed:
                blockers.append(f"{symbol} missing from pin")
                continue
            gaps = expected - observed[symbol]
            if gaps:
                warm = sum(day < entry for day in gaps)
                blockers.append(f"{symbol} missing {warm} warm-up and {len(gaps)-warm} test closes"
                                f" (first {min(gaps)})")
        for h in histories:
            for item in h["exclusions"]:
                day = item["original"]["session"]
                if day and days[0] <= day <= days[-1]:
                    warnings.append(f'{h["code"]} excluded {day} ({item["reason"]})')
        # A missing close already blocks the candidate. Never infer that a
        # shorter interval passes just because a longer one did, or vice versa.
        if not blockers:
            report, panel = explore.inspect_panel(dict(dataset,histories=histories),days)
            for address, item in report["instruments"].items():
                blockers.extend(f"{address} {v}" for v in item["blockers"])
                warnings.extend(f"{address} {v}" for v in item["warnings"])
            if not blockers and (report["state"] != "READY" or report["common_sessions"] != days
                                 or panel.keys() != set(symbols) or
                                 any([r["date"] for r in p] != days for p in panel.values())):
                blockers.append("Incomplete reconstructed calendar")
        rows.append(dict(year=year, entry=entry, anchor=days[0], warmup=days.index(entry),
                         sessions=len(days)-days.index(entry), blockers=blockers, warnings=warnings,
                         state="BLOCKED" if blockers else "READY"))
    return dict(saved=saved, through=days[-1], symbols=symbols, rows=rows,
                bundle_sha256=inputs["bundle_sha256"], research_authorized=False,
                earliest=next((r["year"] for r in rows if not r["blockers"]),None))


def render(data):
    parts = []
    for r in data["rows"]:
        notes = r["blockers"] + r["warnings"]
        detail = ""
        if notes:
            detail = (f'<details><summary>{len(r["blockers"])} blockers, {len(r["warnings"])} notes</summary>'
                      + "<br>".join(escape(note) for note in notes) + "</details>")
        mark = " (saved)" if r["year"] == data["saved"] else ""
        parts.append(f'<tr><th>{r["year"]}{mark}</th><td>{escape(r["anchor"])} ({r["warmup"]})</td>'
                     f'<td>{escape(r["entry"])} ({r["sessions"]})</td><td>{escape(r["state"])}</td>'
                     f'<td style="white-space:normal">{detail}</td></tr>')
    return f"""<section><h2>Historical coverage</h2>
<p>{escape(", ".join(data["symbols"]))} through {escape(data["through"])}.
Earliest eligible start · {data["earliest"] or "none"}.</p>
<p>Each start requires the full XNYS warm-up, including BIL. Missing closes stop further checks
for that start. Ready means eligible for exploratory replay only. No portfolio returns were scored.</p>
<div style="overflow:auto"><table><thead><tr><th>Start</th><th>Warm-up (closes)</th>
<th>Entry (closes)</th><th>History</th><th>Details</th></tr></thead>
<tbody>{"".join(parts)}</tbody></table></div></section>"""
