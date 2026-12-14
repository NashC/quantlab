"""Compare the entire ETF warehouse to pinned source objects without making requests."""
import argparse
import collections
import json
import sys
from datetime import date, datetime
from decimal import Decimal, localcontext
from pathlib import Path

import duckdb

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from historian import HOME, read, require


def _verify_selection(db):
    # A changed view must not silently reroute a fund to another vintage.
    inventory = """
        SELECT c.ticker,c.snapshot,c.captured,c.batch,c.check_status,c.missing_sessions,c.excluded_quotes,
               c.research_authorized,min(session) first_session,max(session) last_session,count(*) bars
        FROM captures c JOIN prices USING(snapshot,ticker) GROUP BY 1,2,3,4,5,6,7,8"""
    queries = {"inventory": inventory, "longest_capture": inventory + """
        QUALIFY row_number() OVER (PARTITION BY c.ticker ORDER BY max(session) DESC, min(session),
                                   c.captured DESC, c.snapshot)=1"""}
    for table in ("prices", "distributions", "splits"):
        queries["selected_" + table] = f"""SELECT f.*, a.check_status, a.research_authorized
             FROM {table} f JOIN longest_capture a USING(snapshot,ticker)"""
    for view, query in queries.items():
        expected = db.execute(f"SELECT * FROM ({query}) LIMIT 0").description
        actual = db.execute(f"SELECT * FROM {view} LIMIT 0").description
        require(actual == expected, "Changed warehouse selection schema: " + view)
        diff = db.execute(f"""WITH expected AS ({query})
            (SELECT * FROM expected EXCEPT ALL SELECT * FROM {view})
            UNION ALL (SELECT * FROM {view} EXCEPT ALL SELECT * FROM expected) LIMIT 1""").fetchone()
        require(diff is None, "Changed warehouse selection: " + view)


def check(db, history):
    (raw_audit,), = db.execute("SELECT backup_audit FROM verification").fetchall()
    audit = json.loads(raw_audit)
    require(audit["backup_integrity"]=="PASS" and audit["batches"], "Missing backup audit")
    expected = {key: batch for batch,item in audit["batches"].items() for key in item["snapshots"]}
    require(len(expected) == len(audit["batches"]) and all(len(x["snapshots"]) == 1
            for x in audit["batches"].values()), "Ambiguous backup snapshots")
    _verify_selection(db)
    observed = set()
    counts = collections.Counter()
    groups = collections.defaultdict(list)
    panels = {}
    for (key, ticker, selected, status, authorized, batch, receipt, missing, excluded_count,
         captured, volume_basis, quality) in db.execute("""
            SELECT c.snapshot, c.ticker, l.ticker IS NOT NULL, c.check_status, c.research_authorized,
                   c.batch, c.receipt, c.missing_sessions, c.excluded_quotes,c.captured,c.volume_basis,c.quality_json
            FROM captures c LEFT JOIN longest_capture l USING(snapshot,ticker)
            ORDER BY c.ticker, c.snapshot""").fetchall():
        m = read(history/"snapshots",key)
        symbol = ticker.removesuffix(".US")
        fund = m["funds"][symbol]
        source, = m["sources"]
        files = source["files"]
        require(authorized is False and status == fund["status"] and expected[key]==batch
                and files["receipt.json"]==receipt and missing==fund["coverage"]["missing_sessions"],
                "Unverified capture")
        delivery = read(history/"objects",receipt)
        require(m["provider"] == "EODHD" and m["schema"] in (2, 3)
                and ticker == symbol + ".US" and symbol in source["symbols"]
                and volume_basis == source["volume_basis"] and json.loads(quality) == fund
                and captured == datetime.fromisoformat(delivery["completed"]), "Changed capture metadata")
        if key not in observed:
            members = db.execute("SELECT ticker FROM captures WHERE snapshot=? ORDER BY ticker", [key]).fetchall()
            require(members == sorted((s+".US",) for s in source["symbols"]), "Changed snapshot membership")
            panels[key] = read(history/"objects", m["normalized_sha256"])
            require(set(panels[key]) == set(source["symbols"]), "Changed normalized membership")
        panel = panels[key].pop(symbol)
        observed.add(key)
        counts["fund_captures"] += 1
        skip = set(fund["evidence"].get("excluded_zero_volume",[]))
        require(len(skip)==excluded_count, "Changed exclusion count")
        for kind, table, cols, fields in (
            ("eod","prices","session,open_price,high,low,close_price,adjusted_close,volume",
             ("open","high","low","close","adjusted_close","volume")),
            ("div","distributions","ex_date,currency,original_amount,adjusted_amount,declared,recorded,payable",
             ("currency","unadjustedValue","value","declarationDate","recordDate","paymentDate")),
            ("splits","splits","ex_date,terms",("split",)),
        ):
            name = symbol+"-"+kind+".json"
            raw = read(history/"objects",files[name])
            data = db.execute(f"SELECT {cols} FROM {table} WHERE snapshot=? AND ticker=? ORDER BY 1",
                              [key,ticker]).fetchall()
            original = sorted((x for x in raw if kind!="eod" or x["date"] not in skip),
                              key=lambda x:x["date"])
            endpoint = delivery["files"][name]
            stored = db.execute("""SELECT response, original_rows, included_rows, flagged, received,
                                          requested_from, requested_through
                                   FROM endpoints WHERE snapshot=? AND ticker=? AND kind=?""",
                                [key,ticker,kind]).fetchall()
            require(stored==[(files[name],len(raw),len(original),name in delivery["flags"],
                              datetime.fromisoformat(endpoint["received"]),
                              date.fromisoformat(endpoint["first"]),date.fromisoformat(endpoint["through"]))]
                    and endpoint["sha256"]==files[name] and endpoint["rows"] == len(raw),
                    "Changed endpoint accounting")
            series = panel[{"eod":"bars", "div":"dividends", "splits":"splits"}[kind]]
            require([r["date"] for r in series] == [r["date"] for r in original], "Changed normalized dates")
            if kind == "eod":
                require({r["date"] for r in raw if r["volume"] == 0} == skip, "Invalid excluded prices")
                require(all(Decimal(a[field]) == Decimal(b[field]) for a,b in zip(series, original)
                            for field in fields), "Changed normalized price")
            elif kind == "div":
                require(all(Decimal(a["amount"]) == Decimal(b["unadjustedValue"])
                            for a,b in zip(series, original)), "Changed normalized cash")
            for row, (day,*values) in zip(original,data,strict=True):
                require(row["date"]==day.isoformat(),"Changed date")
                for name,value in zip(fields,values,strict=True):
                    source_value = row.get(name)
                    if name.endswith("Date") and value is not None:
                        value = value.isoformat()
                    if isinstance(value,Decimal) and isinstance(source_value,str):
                        source_value = Decimal(source_value)
                    require(value==source_value, "Changed field: "+name)
            if kind == "splits" and data:
                with localcontext(prec=30):
                    for normalized, raw_event in zip(series, original, strict=True):
                        new, old = map(Decimal, raw_event["split"].split("/"))
                        require(new > 0 and old > 0 and new / old == Decimal(normalized["ratio"]),
                                "Split ratio disagrees with original terms")
                ratios = db.execute("""SELECT ex_date,new_per_old FROM splits
                                       WHERE snapshot=? AND ticker=? ORDER BY 1""",[key,ticker]).fetchall()
                require([(d.isoformat(), r) for d,r in ratios] ==
                        sorted((r["date"],r["ratio"]) for r in panel["splits"]), "Changed split ratio")
            counts[table] += len(data)
        if selected:
            flags = fund["validation"]["flags"]
            excluded = [v for v in flags if v["reason"]!="return_gap" or
                        fund["cash_diagnostics"].get(v["date"])!="consistent_with_backward_adjustment"]
            evidence = fund["evidence"]
            if (excluded or skip or fund["coverage"]["status"]!="PASS" or evidence["receipt_review"]
                    or fund["actions"]!="EODHD reported" or evidence.get("gaps")
                    or set(evidence["flagged_responses"])-{symbol+"-eod.json"}):
                group = "other_review"
            elif flags:
                group = "return_flags_fit_prior_discount"
            elif status=="PASS":
                group = "internal_checks_pass"
            else:
                group = "other_review"
            groups[group].append(ticker)
    require(observed==expected.keys(), "Missing snapshots")
    require(db.execute("SELECT count(*) FROM endpoints").fetchone()[0]==audit["reservations_matched"],
            "Incomplete endpoint accounting")
    for table in ("prices","distributions","splits"):
        require(db.execute("SELECT count(*) FROM "+table).fetchone()[0]==counts[table],"Extra rows")
    require(counts["fund_captures"]*3==audit["reservations_matched"], "Incomplete source accounting")
    return dict(research_authorized=False, source_reconciliation="PASS", counts=dict(counts),
                selected_capture_diagnostics=dict(groups))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    with duckdb.connect(str(parser.parse_args().database), read_only=True,
                        config={"enable_external_access": False}) as db:
        print(json.dumps(check(db,HOME/"history"),indent=2))
