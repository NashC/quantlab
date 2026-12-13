"""Explain withheld issuer intervals without imputing shares or changing source decisions."""

from collections import Counter
from datetime import date
from decimal import Context, Decimal, localcontext

from quantlab.calendar import xnys
from quantlab.fund_flows import _jump

_FIELDS = ("nav_usd", "shares_outstanding")


def _endpoint(row):
    return {key: row[key] for key in ("date", *_FIELDS)}


def _finding(row, prior):
    """Compare only adjacent sessions. A reported split can mask large raw changes."""
    finding = dict(date=row["date"], reason=row["flow_status"], current=_endpoint(row),
                   previous=_endpoint(prior) if prior else None, ratios={}, jumps=[])
    if prior:
        for field in _FIELDS:
            if row[field] is None or prior[field] is None:
                continue
            before, after = Decimal(prior[field]), Decimal(row[field])
            finding["ratios"][field] = format(after / before, ".10g")
            if _jump(before, after):
                finding["jumps"].append(field)
    if finding["reason"] == "previous_basis_review":
        if not prior or prior["flow_status"] != "basis_review":
            raise ValueError("Following guard without a prior jump")
        finding["trigger_date"] = prior["date"]
    if finding["reason"] == "basis_review" and not finding["jumps"]:
        raise ValueError("Jump flag without a triggering change")
    return finding


def review(rows, *, baseline: date | None = None, through: date | None = None):
    """Reconcile the monitor's withheld count to dated findings for one replayed fund."""
    dates = [r["date"] for r in rows]
    if not dates or dates != sorted(set(dates)) or len({r["symbol"] for r in rows}) != 1:
        raise ValueError("Expected ordered distinct observations from one fund")
    first, last = date.fromisoformat(dates[0]), date.fromisoformat(dates[-1])
    calendar = xnys(first, last)
    by_day = {r["date"]: r for r in rows}
    previous = None
    if baseline is not None or through is not None:
        if (baseline is None or through is None or not first <= baseline < through <= last
                or not calendar.is_session(baseline) or not calendar.is_session(through)):
            raise ValueError("Supply an opening close and later cutoff on XNYS sessions inside the workbook")
        previous = by_day.get(baseline.isoformat())
        if not previous:
            raise ValueError("Missing opening observation for flow review")
        first, last = calendar.next_session(baseline).date(), through
    sessions = calendar.sessions_in_range(first, last)
    findings, clusters, missing = [], [], []
    cluster = None
    estimated = initial = 0
    with localcontext(Context(prec=40)):
        for session in sessions:
            day = session.date().isoformat()
            row = by_day.get(day)
            if row is None:
                missing.append(day)
                previous = cluster = None
                continue
            if row["flow_status"] in ("estimated", "first_session"):
                estimated += row["flow_status"] == "estimated"
                initial += row["flow_status"] == "first_session"
                cluster = None
            else:
                if cluster is None:
                    cluster = dict(first=day, count=0)
                    clusters.append(cluster)
                cluster["last"] = day
                cluster["count"] += 1
                findings.append(_finding(row, previous))
            previous = row
    reasons = Counter(f["reason"] for f in findings)
    jumps = Counter("+".join(f["jumps"]) for f in findings if f["reason"] == "basis_review")
    return dict(symbol=rows[0]["symbol"], first=first.isoformat(), last=last.isoformat(),
                baseline=baseline.isoformat() if baseline else None,
                expected_sessions=len(sessions), estimated=estimated, first_sessions=initial,
                withheld=len(findings), reasons=dict(reasons), jump_fields=dict(jumps),
                missing_sessions=missing, clusters=clusters, findings=findings)
