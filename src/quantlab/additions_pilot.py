"""Fixed event cohort at index entry, no inference of continuing membership or investability."""
import argparse
from datetime import date
from decimal import Decimal, localcontext
import json
from pathlib import Path

from quantlab import explore, explore_inputs, pilot_projection, stock_portfolio
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.records import record

ENTRY = "2024-06-24"
STOCKS = ("CRWD","GDDY","KKR")
CODES = (*STOCKS,"SPY")
FEE = Decimal("0.0005")


def calendar():
    return explore.sessions_for(date.fromisoformat(ENTRY), date(2024,8,1))[:22]


def inputs(db, evidence, days):
    require(set(evidence)==set(STOCKS) and all(v["eligible"] is True and v["effective"]==ENTRY
            and v["known_on"]<=ENTRY and k==v["ticker"] for k,v in evidence.items()),
            "Unverified addition or incomplete event cohort")
    require(days==calendar() and len(days)==22,"Unexpected holding window")
    return _validated_prices(db, CODES, days)


def _outside_volume_flags(db, code, days, flags):
    """Reconcile every zero-volume bar without waiving any in the required window."""
    if not isinstance(flags, dict) or set(flags) != {"zero_volume"}:
        return False
    count = flags["zero_volume"]
    if type(count) is not int or count <= 0:
        return False
    actual, unique, outside = db.execute("""SELECT count(*),count(distinct session),count(*) FILTER (
        WHERE session < ? OR session > ?) FROM prices JOIN receipts USING(id)
        WHERE market='US' AND code=? AND kind='eod' AND volume=0""",
        [days[0],days[-1],code]).fetchone()
    return actual == unique == outside == count


def _validated_prices(db, codes, days, *, dividends=None):
    """Apply the same archive, action and path checks to a preverified cohort."""
    listing = db.execute("""SELECT code,isin,asset_class,currency FROM listings
            WHERE market='US' AND (code='SPY' OR upper(trim(isin))='US78462F1030')""").fetchall()
    require(listing==[("SPY","US78462F1030","ETF","USD")],"Different benchmark")
    require(not db.execute("SELECT 1 FROM rejects LIMIT 1").fetchone(),"Unassigned source rows")
    histories, warnings = {}, {}
    cash = {}
    if dividends is not None:
        from quantlab.stock_cash_events import extract
        require(dividends == [], "Expected empty dividend ledger")
        dividends.extend(extract(db,codes,days))
        cash = {(e["symbol"],e["ex_date"]):Decimal(e["amount"]) for e in dividends}
    for code in codes:
        captures = db.execute("""SELECT kind,source_rows,intake_state,issues,sha256
            FROM receipts WHERE market='US' AND code=? ORDER BY kind""",[code]).fetchall()
        require([r[0] for r in captures]==["div","eod","splits"],"Incomplete delivery")
        warnings[code] = []
        for kind,n,state,flags,_ in captures:
            if state=="REVIEW":
                require((kind in ("div","splits") and n==0 and json.loads(flags)=={"empty":1}) or
                        (kind=="eod" and _outside_volume_flags(db,code,days,json.loads(flags))),f"Unreviewed intake for {code} ({kind})")
                warnings[code].append([kind,json.loads(flags)])
            else:
                require(state=="STORED" and n>0 and not json.loads(flags),"Invalid source status")
        for table in (("distributions","splits") if dividends is None else ("splits",)):
            require(not db.execute(f"""SELECT 1 FROM {table} JOIN receipts USING(id)
                WHERE market='US' AND code=? AND (ex_date IS NULL OR ex_date BETWEEN ? AND ?)""",
                [code,days[0],days[-1]]).fetchone(),"Corporate action requires an event ledger")
        for kind,n,*_ in captures:
            table = {"div":"distributions","splits":"splits","eod":"prices"}[kind]
            count = db.execute(f"""SELECT count(*) FROM {table} JOIN receipts USING(id)
                WHERE market='US' AND code=? AND kind=?""",[code,kind]).fetchone()[0]
            require(n==count, "Missing or extra delivery rows")
        rows = db.execute("""SELECT session::VARCHAR,close_price,adjusted_close,
                 low>0 AND open_price BETWEEN low AND high AND close_price BETWEEN low AND high
                 AND adjusted_close>0 AND volume>0
            FROM prices JOIN receipts USING(id) WHERE code=? AND market='US'
            AND session BETWEEN ? AND ? ORDER BY session""",[code,days[0],days[-1]]).fetchall()
        require([r[0] for r in rows]==days and all(r[3] for r in rows),
                "Missing, duplicate or invalid close. Keep all constituents.")
        cumulative = Decimal(1)
        for a,b in zip(rows,rows[1:]):
            basis = a[1]-cash.get((code,b[0]),0)
            require(basis>0,"Dividend exceeds prior close")
            # Vendor backward adjustment is a check only. The ledger uses raw closes.
            factor = b[1]/basis
            cumulative *= factor
            require(abs(factor-b[2]/a[2])<=Decimal("0.0001")
                    and abs(cumulative-b[2]/rows[0][2])<=Decimal("0.0001"),
                    "Unexplained adjusted path")
        histories[code] = [r[1] for r in rows]
    return histories,warnings


def account(prices, codes, days, *, fee=FEE):
    require(codes and len(set(codes))==len(codes) and len(days)>=3 and
            all(k in prices and len(prices[k])==len(days) and
                all(x.is_finite() and x>0 for x in prices[k]) for k in codes),
            "Invalid prices or duplicate holdings")
    with localcontext() as ctx:
        ctx.prec = 80
        cash = Decimal(10000)
        initial = {k:prices[k][1] for k in codes}
        shares, cash, _, buy_fee = stock_portfolio._fill({},initial,cash,list(codes),fee)
        marks = [Decimal(10000)]
        for i in range(1,len(days)):
            marks.append(cash + sum(shares[k]*prices[k][i] for k in codes))
        final = {k:prices[k][-1] for k in codes}
        marked = {k:shares[k]*final[k] for k in codes}
        _, proceeds, _, sell_fee = stock_portfolio._fill(marked,final,cash,[],fee)
        marks[-1] = proceeds
        peak, drawdown = marks[0], Decimal(0)
        for mark in marks:
            peak = max(peak,mark)
            drawdown = min(drawdown, mark/peak-1)
        return dict(net_return=proceeds/marks[0]-1,ending_cash=proceeds,drawdown=drawdown,
                    buy_fee=buy_fee,sell_fee=sell_fee,marks=marks)


def run():
    from quantlab import dated_additions
    days = calendar()
    with pilot_projection.open_panel(CODES) as db:
        evidence = dated_additions.verify(db)
        prices,warnings = inputs(db,evidence,days)
        receipts = dict(db.execute("SELECT job,sha256 FROM receipts ORDER BY job").fetchall())
    return dict(schema=1,state="EXPLORATORY_EVENT_ONLY",research_authorized=False,
                evidence=evidence,disclosures=warnings,receipt_lineage=pilot_projection.LINEAGE,
                receipts=receipts,days=days,decision=days[0],purchase=days[1],sale=days[-1],
                prices=prices,fee_bp=5,additions=account(prices,STOCKS,days),
                benchmark=account(prices,["SPY"],days))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    report=run()
    if args.out:
        record(explore_inputs.private_output(args.out),report)
    print(json_bytes(dict(sha256=digest(json_bytes(report)),**{k:report[k] for k in
          ("decision","purchase","sale","state")},**{k:{i:x for i,x in report[k].items() if i!="marks"}
          for k in ("additions","benchmark")})).decode())
