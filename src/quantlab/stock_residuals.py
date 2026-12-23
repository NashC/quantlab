"""Read-only follow-up to stock_archive_actions.classify on the same connection.

Recompute flagged intervals with rational arithmetic. Rounding tests are
counterfactuals at a specified display precision, never evidence of a correction.
A full uninterrupted spell must admit a single adjustment factor to pass the
stronger test. Reported actions break spells, including disputed actions.
"""
from collections import Counter, defaultdict
from fractions import Fraction as F
from itertools import groupby
from math import isclose

from quantlab.historian import require
from quantlab.stock_long_actions import sessions

FOCUS = ("FNGR","VYNE","MOB","JTAI")
HALF = F(1,20000)
_AFFECTED = "(SELECT code FROM stock_action_review WHERE unexplained>0)"


def _range(raw, adjusted, mode):
    """Possible constant adjusted/raw factor, on the observed four-place grid."""
    x = HALF if mode!="adjusted" and (raw*10000).denominator==1 else 0
    y = HALF if mode!="raw" and (adjusted*10000).denominator==1 else 0
    return (adjusted-y)/(raw+x), (adjusted+y)/(raw-x)


def _fit(rows):
    bounds = {mode:None for mode in ("adjusted","raw","joint")}
    for raw,adjusted in rows:
        for mode in bounds:
            lo,hi = _range(raw,adjusted,mode)
            if bounds[mode]:
                a,b = bounds[mode]
                lo,hi = max(lo,a),min(hi,b)
            bounds[mode] = lo,hi
    adj,raw,joint = (lo<=hi for lo,hi in bounds.values())
    return ("either" if adj and raw else "adjusted" if adj else "raw" if raw
            else "joint" if joint else "incompatible")


def _explain(before, after, events, flagged, invalid):
    prior,base = before
    close,adj = after
    require(len(events)<=1,"Ambiguous residual day")
    kind,amount = events[0] if events else ("ordinary",None)
    cash = F(str(amount)) if kind=="cash" else 0
    if kind=="split":
        n,d = amount.split("/")
        prior /= F(n)/F(d)
    if invalid:
        require(prior<=cash and flagged is None,"Invalid basis not reproduced")
        return "invalid_basis"
    require(prior>cash and flagged>1,"Invalid residual")
    observed = adj/base
    difference = min(abs(observed-(close+cash)/prior),abs(observed-close/(prior-cash)))*10000
    require(isclose(float(difference),flagged,rel_tol=1e-10,abs_tol=1e-7),
            "Residual does not match price and action inputs")
    if difference<=1:
        return "threshold_boundary"
    if kind=="cash":
        # Diagnostic for a different discount convention, never a booking rule.
        if close>cash and abs(observed-close/prior/(1-cash/close))*10000<=1:
            return "cash_current_close_fit"
        return "cash_other"
    if kind=="split":
        return "split_day"
    return "ordinary_"+_fit((before,after))


def _one(code, bars, actions, flags, calendar):
    require([d for d,_,_ in bars]==calendar, "Changed residual price grid")
    prices = [(F(str(c)),F(str(a))) for _,c,a in bars]
    require(all(min(p)>0 for p in prices),"Invalid residual input")
    counts,spells = Counter(),Counter()
    worst = None
    start = 0
    ordinary = 0
    # A weekend or holiday action separates the two adjacent sessions too.
    # Do not infer that it was paid or executed on the following session.
    from bisect import bisect_left
    breaks = {bisect_left(calendar, day) for day in actions}
    for i,day in enumerate(calendar):
        if i in breaks:
            if ordinary:
                spells[_fit(prices[start:i])] += ordinary
            start,ordinary = i,0
        if day not in flags:
            continue
        require(i>0,"Residual lacks prior session")
        bp,invalid = flags[day]
        label = _explain(prices[i-1],prices[i],actions.get(day,[]),bp,invalid)
        if i in breaks and day not in actions:
            label = "off_calendar_action_gap"
        counts[label] += 1
        if label.startswith("ordinary_"):
            ordinary += 1
        if bp is not None and (worst is None or bp>worst["residual_bp"]):
            worst = dict(session=day,residual_bp=float(bp),classification=label,
                         prior_raw=str(bars[i-1][1]),raw=str(bars[i][1]),
                         prior_adjusted=str(bars[i-1][2]),adjusted=str(bars[i][2]))
    if ordinary:
        spells[_fit(prices[start:])] += ordinary
    require(sum(counts.values())==len(flags),"Unmatched residual dates")
    return dict(code=code,unexplained=len(flags),classifications=dict(counts),
                ordinary_by_spell_fit=dict(spells),worst=worst)


def investigate(db):
    """Only request bars for affected symbols, then stream them one code at a time."""
    expected = dict(db.execute("SELECT code,unexplained FROM stock_action_review "
                               "WHERE unexplained>0").fetchall())
    flags = defaultdict(dict)
    for code,day,bp,invalid in db.execute("""SELECT code,session::VARCHAR,residual_bp,invalid_basis
            FROM stock_action_exceptions WHERE residual_bp>1 OR invalid_basis
            ORDER BY code,session""").fetchall():
        require(day not in flags[code],"Duplicate residual")
        flags[code][day] = bp,invalid
    require({c:len(f) for c,f in flags.items()}==expected,"Inconsistent residual totals")
    calendar = sessions()
    results = []
    if expected:
        events = defaultdict(lambda:defaultdict(list))
        for table,kind,field in (("distributions","cash","original_amount"),("splits","split","terms")):
            for code,day,value in db.execute(f"""SELECT code,ex_date::VARCHAR,{field}
                    FROM {table} JOIN receipts USING(id) JOIN {_AFFECTED} USING(code)
                    WHERE market='US' AND kind=? AND ex_date BETWEEN ? AND ?""",
                    ["div" if kind=="cash" else "splits",calendar[0],calendar[-1]]).fetchall():
                events[code][day].append((kind,value))
        cursor = db.execute(f"""SELECT code,session::VARCHAR,close_price,adjusted_close
            FROM stock_bars JOIN {_AFFECTED} USING(code) ORDER BY code,session""")
        def stream():
            while batch:=cursor.fetchmany(2048):
                yield from batch
        for code,rows in groupby(stream(),key=lambda r:r[0]):
            results.append(_one(code,[r[1:] for r in rows],events[code],flags[code],calendar))
    require({r["code"]:r["unexplained"] for r in results}==expected,"Missing residual listings")
    results.sort(key=lambda r:(-r["unexplained"],r["code"]))
    totals = Counter()
    spells = Counter()
    for row in results:
        totals.update(row["classifications"])
        spells.update(row["ordinary_by_spell_fit"])
    return dict(totals=dict(listings=len(results),unexplained=sum(expected.values()),
                            ordinary=sum(spells.values()),waived=0),
                classifications=dict(totals),ordinary_by_spell_fit=dict(spells),
                largest_contributors=results[:10], by_listing=results,
                focus={r["code"]:r for r in results if r["code"] in FOCUS},
                rounding_assumption="Half a four-place price unit on grid-aligned marks only. "
                    "Spell counts weight flagged intervals, not spells. Compatibility is not proof.",
                eligible_for_backtest=False,research_authorized=False)
