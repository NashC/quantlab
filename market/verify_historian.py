"""Compare the entire ETF warehouse to pinned source objects without making requests."""
import argparse
import collections
import json
import sys
from decimal import Decimal
from pathlib import Path

import duckdb

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from historian import HOME, read, require


def check(db, history):
    audit = json.loads(db.execute("SELECT backup_audit FROM verification").fetchone()[0])
    require(audit["backup_integrity"]=="PASS" and audit["batches"], "Missing backup audit")
    expected = {key: batch for batch,item in audit["batches"].items() for key in item["snapshots"]}
    observed = set()
    counts = collections.Counter()
    groups = collections.defaultdict(list)
    for key, ticker, selected, status, authorized, batch, receipt, missing, excluded_count in db.execute("""
            SELECT c.snapshot, c.ticker, l.ticker IS NOT NULL, c.check_status, c.research_authorized,
                   c.batch, c.receipt, c.missing_sessions, c.excluded_quotes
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
            stored = db.execute("""SELECT response, original_rows, included_rows, flagged
                                   FROM endpoints WHERE snapshot=? AND ticker=? AND kind=?""",
                                [key,ticker,kind]).fetchall()
            require(stored==[(files[name],len(raw),len(original),name in delivery["flags"])]
                    and endpoint["sha256"]==files[name], "Changed endpoint accounting")
            for row, (day,*values) in zip(original,data,strict=True):
                require(row["date"]==day.isoformat(),"Changed date")
                for name,value in zip(fields,values,strict=True):
                    source_value = row.get(name)
                    if name.endswith("Date") and value is not None:
                        value = value.isoformat()
                    if isinstance(value,Decimal) and isinstance(source_value,str):
                        source_value = Decimal(source_value)
                    require(value==source_value, "Changed field: "+name)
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
    with duckdb.connect(str(parser.parse_args().database),read_only=True) as db:
        print(json.dumps(check(db,HOME/"history"),indent=2))
