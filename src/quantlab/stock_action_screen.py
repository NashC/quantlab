"""Read-only single-provider stock action reconciliation for a verified venue cohort.

A numerical match cannot establish membership, settlement or delisting proceeds.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import groupby

from quantlab import explore, explore_eligibility, explore_returns
from quantlab.historian import require


def _diagnose(code, bars, days, receipts, actions):
    report = dict(reconciled=False, blockers=[], matching_conventions=[], empty_endpoints=[],
                  action_counts=dict(distributions=0, splits=0), unresolved_events=[],
                  daily_breaches=[], paths={}, research_authorized=False)
    reasons = report["blockers"]
    for kind in ("eod","div","splits"):
        captures = receipts.get(kind, [])
        if len(captures) != 1:
            reasons.append("Expected exactly one " + kind + " receipt")
            continue
        count, state = captures[0]
        if state != "STORED" or count is None or count < 0 or (kind == "eod" and count < len(days)):
            reasons.append("Incomplete " + kind + " receipt")
        if kind != "eod":
            key = "distributions" if kind=="div" else "splits"
            if len(actions[key]) != count:
                reasons.append("Incomplete " + kind + " rows")
            if count == 0:
                report["empty_endpoints"].append(kind)
    if [day for _,day,*_ in bars] != days:
        reasons.append("Missing, duplicated or off-calendar prices")
    if any(not valid for *_,valid in bars):
        reasons.append("Invalid price or volume")
    prices = {day:(close,adj) for _,day,close,adj,valid in bars if valid}
    # The cross-checks for named ETFs must not carry over to a reused stock ticker.
    events = dict(actions, code="US common stock")
    cash, splits = explore_eligibility._events(events, prices, days[0], days[-1], report)
    if reasons:
        report["closure_exclusion"] = "unresolved_inputs"
        return report
    terms = [dict(date=d, close=prices[d][0], adjusted_close=prices[d][1],
                  cash=format(cash.get(d,0),"f") if i else None,
                  split=format(splits.get(d,1),"f") if i else None)
             for i,d in enumerate(days)]
    result, _ = explore_returns.reconstruct(terms)
    reasons.extend(result["blockers"])
    report.update(matching_conventions=result["matching_conventions"], paths=result["paths"],
                  daily_breaches=[s.split()[0] for s in reasons if "unexplained adjusted return gap" in s],
                  worst_daily=result["worst_residual"], convention_counts=result["convention_counts"],
                  reconciled=bool(result["matching_conventions"]) and not reasons)
    # Run the same ETF-derived hypothesis on matching and blocked histories alike.
    # This result can neither override a failed check nor disqualify a prior match.
    from quantlab.shared_adjustment_review import inspect
    if all(Decimal(t["close"]) > Decimal(t["cash"]) for t in terms[1:]) and result["paths"]:
        probe = inspect(terms)
        require(sorted(probe["breaches"]) == report["daily_breaches"], "Different stock breaches")
        report["closure_probe"] = probe["models"]["after_closure"]
    else:
        report["closure_exclusion"] = "nonpositive_current_basis" if result["paths"] else "incomplete_path"
    return report


def screen(db, days, codes):
    """Use only pre-screened US common stocks on the caller's verified read-only snapshot."""
    require(codes and list(codes)==sorted(set(codes)), "Expected distinct ordered stock codes")
    require(len(days)>=2 and days==explore.sessions_for(date.fromisoformat(days[0]),
            date.fromisoformat(days[-1])), "Expected consecutive exchange sessions")
    receipts = defaultdict(lambda: defaultdict(list))
    for code,kind,n,state in db.execute("""
        SELECT code,kind,source_rows,intake_state FROM receipts WHERE market='US'
        AND kind IN ('eod','splits','div') AND code IN (SELECT unnest(?))
    """,[codes]).fetchall():
        receipts[code][kind].append((n,state))
    # Reconcile the full capture before using its in-window projection.
    counts = dict(db.execute("""
        SELECT code,count(*) FROM prices JOIN receipts USING(id)
        WHERE market='US' AND kind='eod' AND code IN (SELECT unnest(?)) GROUP BY code
    """,[codes]).fetchall())
    for code in codes:
        rows = receipts[code]["eod"]
        if len(rows)==1 and rows[0][0] != counts.get(code,0):
            rows[0]=(None,rows[0][1])
    actions = {code:dict(distributions=[],splits=[]) for code in codes}
    for kind, table, fields in (("div","distributions","currency,original_amount"),
                                ("splits","splits","terms")):
        query = f"""
            SELECT code,ex_date::VARCHAR,{fields} FROM {table} JOIN receipts USING(id)
            WHERE market='US' AND kind=? AND code IN (SELECT unnest(?)) ORDER BY code,ex_date,ordinal
        """
        for code,day,*values in db.execute(query,[kind,codes]).fetchall():
            event = (dict(currency=values[0],original_amount=values[1]) if kind=="div"
                     else dict(terms=values[0]))
            actions[code][table].append(dict(event,ex_date=day))
    cursor = db.execute("""
        SELECT code,session::VARCHAR,close_price::VARCHAR,adjusted_close::VARCHAR,
               low>0 AND open_price BETWEEN low AND high AND close_price BETWEEN low AND high
               AND adjusted_close>0 AND volume>0 AS valid
        FROM prices JOIN receipts USING(id)
        WHERE market='US' AND kind='eod' AND code IN (SELECT unnest(?))
          AND session BETWEEN ? AND ? ORDER BY code,session
    """,[codes,days[0],days[-1]])
    def stream():
        while chunk := cursor.fetchmany(8192):
            yield from chunk
    result = {}
    for code, group in groupby(stream(),key=lambda row:row[0]):
        result[code] = _diagnose(code,list(group),days,receipts[code],actions[code])
    for code in codes:
        if code not in result:
            result[code] = _diagnose(code,[],days,receipts[code],actions[code])
    return {c:result[c] for c in codes}
