"""Localize non-action flags that fail the full-period precision test.

Requires the same transaction as stock_archive_actions.classify. Observed
prices remain unchanged. A candidate bad mark is not evidence of which field
is wrong, and a sustained shift does not establish a missing corporate action.
"""
from bisect import bisect_left
from collections import Counter, defaultdict
from fractions import Fraction as F
from itertools import groupby

from quantlab import stock_residuals as residual
from quantlab.historian import require

JTAI = [
    dict(day="2024-11-12",new_per_old="1/225",
         source="https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2024-543"),
    dict(day="2026-04-08",new_per_old="1/200",
         source="https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2026-224"),
]


def _common(bounds):
    return max(lo for lo,_ in bounds)<=min(hi for _,hi in bounds)


def _minimum_conflicts(bounds):
    """One-dimensional interval sweep. Include both endpoints of rounding ties."""
    points = [(lo,-1) for lo,_ in bounds]+[(hi,1) for _,hi in bounds]
    best = live = 0
    for _,direction in sorted(points):
        live -= direction
        best = max(live,best)
    return len(bounds)-best


def _isolation(bounds,i):
    # The middle observation alone is incompatible with each neighbor. Removing
    # it must leave the surrounding two marks on each side jointly compatible.
    if i<2 or i+2>=len(bounds):
        return False
    return (not _common(bounds[i-1:i+1]) and not _common(bounds[i:i+2])
            and _common(bounds[i-2:i]+bounds[i+1:i+3]))


def _pattern(bounds,i):
    """Label the return ending at i, never crossing a reported action boundary."""
    suspects = [k for k in (i-1,i) if _isolation(bounds,k)]
    if len(suspects)==1:
        return "isolated_mark_candidate",suspects[0]
    left,right = bounds[max(0,i-5):i],bounds[i:i+5]
    if len(left)==len(right)==5:
        if _common(left+right):
            return "locally_consistent",None
        if _common(left) and _common(right):
            return "persistent_shift_candidate",None
    if _common(bounds[i-1:i+1]):
        return "pair_consistent_only",None
    return "unstable_or_short",None


def _segment(code,days,prices,flags):
    bounds = [residual._range(raw,adj,"joint") for raw,adj in prices]
    if _common(bounds):
        return None
    patterns = Counter()
    suspects = set()
    changes = []
    worst = min(flags,key=lambda i: (-flags[i],i))
    for i in flags:
        label, suspect = _pattern(bounds,i)
        patterns[label] += 1
        if suspect is not None:
            suspects.add(days[suspect])
        if label=="persistent_shift_candidate":
            changes.append(days[i])
    return dict(code=code,start=days[0],end=days[-1],marks=len(days),
                first_flag=days[min(flags)],last_flag=days[max(flags)],
                flagged_intervals=len(flags),patterns=dict(patterns),
                isolated_marks=sorted(suspects),shift_dates=sorted(changes),
                minimum_conflicting_marks=_minimum_conflicts(bounds),
                worst_session=days[worst],worst_bp=float(flags[worst]))


def _anchor(days,prices,flags,events):
    """What if the two announced reverse splits were the only adjustments?

    The second notice postdates the window. Use only for historical vendor
    basis diagnostics, never for a signal, position change or valuation.
    """
    spans=[]
    cut=bisect_left(days,JTAI[0]["day"])
    for first,end,scale in ((0,cut,225*200),(cut,len(days),200)):
        conflicts=[]
        for i in range(first,end):
            lo,hi=residual._range(*prices[i],"joint")
            if not lo<=scale<=hi:
                conflicts.append(i)
        mismatch=set(conflicts)
        affected=sum(i in mismatch or i-1 in mismatch for i in flags if first<i<end)
        spans.append(dict(start=days[first],end=days[end-1],marks=end-first,
                          hypothetical_adjusted_per_raw=scale,conflicting_marks=len(conflicts),
                          flagged_intervals_touching_conflict=affected,
                          first_conflicts=[days[i] for i in conflicts[:5]]))
    return dict(notices=JTAI,spans=spans,
                archived_in_window_splits=[dict(day=day,terms=value) for day in sorted(events)
                                           for kind,value in events[day] if kind=="split"],
                retrospective_only=True)


def _review(code,rows,calendar,events,flags):
    require([r[0] for r in rows]==calendar,"Changed break calendar")
    prices=[(F(str(c)),F(str(a))) for _,c,a in rows]
    require(all(min(p)>0 for p in prices),"Invalid price")
    cuts=sorted({0,len(calendar)}|{bisect_left(calendar,day) for day in events})
    ordinary={}
    for day,(bp,invalid) in flags.items():
        i=bisect_left(calendar,day)
        require(0<i<len(calendar) and calendar[i]==day,"Missing flagged session")
        label=residual._explain(prices[i-1],prices[i],events.get(day,[]),bp,invalid)
        if i not in cuts and label.startswith("ordinary_"):
            ordinary[i]=bp
    segments=[]
    for start,end in zip(cuts,cuts[1:]):
        subset={i-start:bp for i,bp in ordinary.items() if start<i<end}
        if subset:
            part=_segment(code,calendar[start:end],prices[start:end],subset)
            if part:
                segments.append(part)
    anchor=_anchor(calendar,prices,ordinary,events) if code=="JTAI" else None
    return segments,len(ordinary),anchor


def investigate(db):
    """Stream only affected listings, returning bounded detail for follow-up."""
    expected=dict(db.execute("SELECT code,unexplained FROM stock_action_review "
                             "WHERE unexplained>0").fetchall())
    flags=defaultdict(dict)
    for code,day,bp,invalid in db.execute("""SELECT code,session::VARCHAR,residual_bp,invalid_basis
            FROM stock_action_exceptions WHERE residual_bp>1 OR invalid_basis""").fetchall():
        require(day not in flags[code],"Duplicate flagged interval")
        flags[code][day]=(bp,invalid)
    require({k:len(v) for k,v in flags.items()}==expected,"Mismatched flag counts")
    calendar=residual.sessions()
    events=defaultdict(lambda:defaultdict(list))
    segments=[]
    ordinary=0
    anchor=None
    if expected:
        for table,kind,field in (("distributions","cash","original_amount"),("splits","split","terms")):
            for code,day,value in db.execute(f"""SELECT code,ex_date::VARCHAR,{field}
                    FROM {table} JOIN receipts USING(id) JOIN {residual._AFFECTED} USING(code)
                    WHERE market='US' AND kind=? AND ex_date BETWEEN ? AND ?
                    ORDER BY code,ex_date,ordinal""",
                    ["div" if kind=="cash" else "splits",calendar[0],calendar[-1]]).fetchall():
                events[code][day].append((kind,value))
        cursor=db.execute(f"""SELECT code,session::VARCHAR,close_price,adjusted_close
            FROM stock_bars JOIN {residual._AFFECTED} USING(code) ORDER BY code,session""")
        def stream():
            while batch:=cursor.fetchmany(2048):
                yield from batch
        seen=set()
        for code,rows in groupby(stream(),key=lambda r:r[0]):
            parts,n,details=_review(code,[r[1:] for r in rows],calendar,events[code],flags[code])
            segments.extend(parts)
            ordinary+=n
            if details:
                anchor=details
            seen.add(code)
        require(seen==expected.keys(),"Missing price paths")
    counts=Counter()
    patterns=Counter()
    for part in segments:
        counts[part["code"]]+=part["flagged_intervals"]
        patterns.update(part["patterns"])
    segments.sort(key=lambda x:(-x["flagged_intervals"],x["code"],x["start"]))
    target=sum(counts.values())
    require(sum(patterns.values())==target<=ordinary,"Unreconciled break review")
    return dict(totals=dict(unexplained=sum(expected.values()),ordinary=ordinary,
                            incompatible=target,listings=len(counts),periods=len(segments),
                            distinct_isolated_candidates=sum(len(r["isolated_marks"]) for r in segments),
                            minimum_conflicting_marks=sum(r["minimum_conflicting_marks"] for r in segments),
                            waived=0),
                interval_patterns=dict(patterns),
                by_listing=dict(sorted(counts.items(),key=lambda pair:(-pair[1],pair[0]))),
                first_flag=min((s["first_flag"] for s in segments),default=None),
                last_flag=max((s["last_flag"] for s in segments),default=None),
                period_details=segments, priority_examples=segments[:10],
                jtai=dict(segments=[s for s in segments if s["code"]=="JTAI"],split_check=anchor),
                assumption="Four-decimal rounding where grid-aligned. Five observations per side "
                           "for a sustained change, two per side for an isolated candidate. "
                           "Counts describe inconsistent periods, not confirmed errors.",
                eligible_for_backtest=False,research_authorized=False)
