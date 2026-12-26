"""Check frozen US price exceptions without changing ranks or the execution tape."""
from decimal import Decimal, ROUND_HALF_UP
import json

from quantlab.gold_quarter_lab import PARENT, checked, require

AUDIT = "2e530d7a3f8d73df4c19ccbc63f5da2233965a080b150ce16350dd5422ac7358"
SPY = "https://finance.yahoo.com/quote/SPY/history/"
# Listing, raw close pair, contemporaneous cash, and independent references.
EVIDENCE = {
    ("ECYT", "2014-05-02"): (
        62747, ("17.38", "6.62"), "0",
        ["https://securities.stanford.edu/filings-case.html?id=105241",
         "https://www.sec.gov/Archives/edgar/data/1235007/000114420414026986/v376995_ex99-2.htm"]),
    ("NTRI", "2017-05-04"): (
        97904, None, "0.175",
        ["https://www.sec.gov/Archives/edgar/data/1096376/000156459017007272/ntri-ex991_46.htm",
         "https://www.investing.com/equities/nutrisystems-dividends"]),
    ("SPY", "2015-12-18"): (
        22492, ("204.86", "200.02"), "1.21155",
        [SPY, "https://app.tiingo.com/spy/dividends"]),
    ("SPY", "2018-12-21"): (
        22492, ("247.17", "240.70"), "1.435429",
        [SPY, "https://www.ssga.com/library-content/announcements/etfs/au/distribution-announcement-au-en_gb-spy-20181221.pdf"]),
}


def compare(row, pair, distribution):
    prior, close, adj0, adj, cash, stored = (
        Decimal(str(row[k])) for k in ("prior", "close", "adj0", "adj", "cash", "gross"))
    source_cash = Decimal(distribution)
    require(all(v.is_finite() for v in (prior, close, adj0, adj, cash, stored, source_cash)))
    require(min(close, adj0, adj) > 0 and prior > cash >= 0 and 0 <= source_cash < prior)
    gross = (close+cash)/prior-1
    require(abs(stored-gross) < Decimal("1e-12"))
    adjusted = adj/adj0-1
    back = close/(prior-cash)-1
    # Each stored adjusted close is displayed to four decimal places.
    half = Decimal("0.00005")
    require(adj0 > half)
    fits = (adj-half)/(adj0+half) <= 1+back <= (adj+half)/(adj0-half)
    matches = pair is not None and (prior, close) == tuple(map(Decimal, pair))
    if cash == source_cash:
        treatment = "Exact"
    elif (cash > 0 and source_cash.quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP) == cash):
        treatment = "Rounded"
    else:
        treatment = "Mismatch"
    if treatment == "Mismatch" or not fits or (pair is not None and not matches):
        state = "Review conflict"
    elif pair is None:
        state = "Awaiting raw closes"
    elif cash:
        state = "Closes agree · adjustment explained"
    else:
        state = "Large move corroborated"
    return dict(closes_match=matches, reference_return=float((close+source_cash)/prior-1),
                result=state, cash_check=treatment, reference_cash=distribution,
                gross_return=float(gross), adjusted_return=float(adjusted),
                gross_gap_bp=float((gross-adjusted)*10000),
                back_gap_bp=float((back-adjusted)*10000), fits=bool(fits),
                execution_authorized=False)


def price_review(folder, data):
    path = folder/"price-audit.json"
    checked(path, AUDIT)
    source = json.loads(path.read_bytes())
    require(source["parent"] == data["snapshot"] == PARENT)
    pending = EVIDENCE.copy()
    result = []
    days = [day for q in data["quarters"] for day in q["days"]]
    for row in source["rows"]:
        code, day = row["code"], row["day"]
        require((code, day) in pending)
        key, pair, cash, urls = pending.pop((code, day))
        pos = days.index(day)
        require(key == row["key"] and pos > 0 and days[pos-1] == row["prior_day"])
        require(row["volume"] > 0 and row["status"] == (10 if row["cash"] else 13))
        require(bool(row["cash"]) == (row["receipt"] is not None))
        q = next(q for q in data["quarters"] if day in q["days"])
        require(q["tape"][key][q["days"].index(day)] is None)
        impacted = {r["rule"]: n for r in data["windows"]
                    for d, c, k, n in r["isolated"] if (d, c, k) == (day, code, key)}
        require(impacted)
        result.append(dict(row, **compare(row, pair, cash), rules=impacted, urls=urls))
    require(not pending)
    return result


def extract(package, breadth, folder):
    """Rebuild exactly the reviewed four-row extract or fail without publishing."""
    from hashlib import sha256
    import duckdb

    checked(package/"execution.json", PARENT)
    days = json.loads((package/"execution.json").read_bytes())["markets"]["US"]["days"]
    data = []
    with duckdb.connect(config={"threads": 2}) as db:
        db.read_parquet(str(breadth/"bars-*.parquet")).create_view("bars")
        db.read_parquet(str(breadth/"actions.parquet")).create_view("actions")
        for (code, day), (key, _, _, _) in sorted(EVIDENCE.items(), key=lambda x: (-x[1][0], x[0][1])):
            i = days.index(day)
            rows = db.execute("""select i,px,adj,volume,ret,status,recovered,unmatched
                from bars where id=? and i between ? and ? order by i""", [key,i-1,i]).fetchall()
            require([x[0] for x in rows] == [i-1,i])
            require(all(x[3] > 0 and x[6:] == (False,False) for x in rows))
            acts = db.execute("""select kind,amount,receipt,ordinal,events,wrong_unit,ex_date
                from actions where id=? and i=?""", [key,i]).fetchall()
            require(len(acts) == int(code != "ECYT"))
            require(all(x[0] == "cash" and x[4:6] == (1,False) and str(x[6]) == day for x in acts))
            a,b = rows
            data.append(dict(code=code,key=key,day=day,prior_day=days[i-1],prior=a[1],close=b[1],
                             adj0=a[2],adj=b[2],volume=b[3],gross=b[4],status=b[5],
                             cash=acts[0][1] if acts else 0,receipt=acts[0][2:4] if acts else None))
    payload = json.dumps(dict(parent=PARENT,rows=data),sort_keys=True,allow_nan=False).encode()
    require(sha256(payload).hexdigest() == AUDIT)
    out = folder/"price-audit.json"
    if out.exists():
        checked(out, AUDIT)
    else:
        with out.open("xb") as f:
            f.write(payload)


if __name__ == "__main__":
    from pathlib import Path
    import sys

    extract(*map(Path, sys.argv[1:]))
