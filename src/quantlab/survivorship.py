"""Retrospective entry coverage and attrition. No imputation or return estimates."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from quantlab import archive_catalog as catalog, archive_matrix, rotation_dates
from quantlab import world_trade_dates as dates
from quantlab.codec import digest, json_bytes
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.explore_variants import _folder
from quantlab.historian import require


def _bars(db, codes, days):
    """One usable bar per expected XNYS date. Track any raw observation separately."""
    shape = (len(codes), len(days))
    count = np.zeros(shape, dtype=np.int32)
    valid = np.zeros(shape, dtype=bool)
    # Joining to the calendar deliberately ignores non-session rows. Qualification checks
    # those separately. No directory identity, split or dividend gate enters this proxy.
    cursor = db.execute("""
        WITH names AS (SELECT unnest(?) AS code, generate_subscripts(?,1)-1 AS i),
             calendar AS (SELECT unnest(?)::DATE AS session, generate_subscripts(?,1)-1 AS j)
        SELECT i::INTEGER AS i, j::INTEGER AS j,
               coalesce(p.low > 0 AND p.low <= p.open_price AND p.low <= p.close_price
                 AND p.high >= p.open_price AND p.high >= p.close_price
                 AND p.adjusted_close > 0 AND p.volume > 0, false) AS ok
        FROM receipts r JOIN names USING(code) JOIN prices p USING(id)
        JOIN calendar USING(session) WHERE r.market='US' AND r.kind='eod'
    """, [codes,codes,days,days])
    while True:
        chunk = cursor.fetch_df_chunk(64)
        if not len(chunk):
            break
        ix = (chunk.i.to_numpy(), chunk.j.to_numpy())
        np.add.at(count, ix, 1)
        valid[ix] = chunk.ok.to_numpy()
    return count > 0, valid & (count == 1)


def _profile(days, observed, valid, entry):
    require(0 < entry < len(days) and observed.shape == valid.shape and
            valid.shape[1] == len(days) and not (valid & ~observed).any(), "Invalid coverage")
    opening = valid[:,:entry].all(axis=1)
    at_start = opening & valid[:,entry]
    complete = valid.all(axis=1)
    last = len(days)-1-observed[:,::-1].argmax(axis=1)
    last[~observed.any(axis=1)] = -1
    return opening, at_start, complete, last


def _window(packet, rows, observed, valid):
    days = packet["days"]
    entry = days.index(rotation_dates.entry(packet["window"]))
    opening, start, complete, last = _profile(days, observed, valid, entry)
    ready = set(packet["symbols"])
    failures = {r["code"]: r["reasons"] for r in packet["instruments"] if r["state"]=="BLOCKED"}
    last_ok = len(days)-1-valid[:,::-1].argmax(axis=1)
    last_ok[~valid.any(axis=1)] = -1
    result = dict(first=days[entry], through=days[-1], warmup_start=days[0],
                  prior_closes=entry, by_population={}, records=[])
    for i,row in enumerate(rows):
        code, population = row["code"], row["population"]
        record = result["by_population"].setdefault(population, Counter())
        record["directory"] += 1
        record["prior_complete"] += int(opening[i])
        record["entry_priced"] += int(start[i])
        record["qualified"] += int(code in ready)
        if not start[i]:
            stage = "no_entry_history" if not opening[i] else "invalid_entry"
        elif last[i] < len(days)-1:
            stage = "ends_early"
        elif not complete[i]:
            stage = "other_price_gap"
        elif code not in ready:
            stage = "complete_not_qualified"
        else:
            stage = "complete_qualified"
        record["stage_"+stage] += 1
        if start[i]:
            record["no_usable_final_bar"] += int(last_ok[i] < len(days)-1)
            record["trailing_unusable"] += int(last_ok[i] < last[i])
            record["missing_isin"] += int(not (row["isin"] or "").strip())
            record["retained"] += int(code in ready)
            record["complete_until_early_end"] += int(
                last[i] < len(days)-1 and valid[i,:last[i]+1].all())
        if start[i] or code in ready:
            result["records"].append(dict(code=code, population=population, stage=stage,
                qualified=code in ready, last_observed=days[last[i]] if last[i]>=0 else None,
                last_usable=days[last_ok[i]] if last_ok[i]>=0 else None,
                trailing_sessions=int(last[i]-last_ok[i]), reasons=failures.get(code,[]),
                missing_isin=not (row["isin"] or "").strip()))
    for group in result["by_population"].values():
        require(sum(v for k,v in group.items() if k.startswith("stage_")) == group["directory"]
                and group["retained"] <= group["entry_priced"], "Coverage totals disagree")
        group["retention_rate"] = (group["retained"]/group["entry_priced"]
                                    if group["entry_priced"] else None)
    return result


def audit(folder, key, matrices, ids, database, quality):
    meta, rows = catalog._read(folder, key)
    require(ids and len(ids)==len(set(ids)), "Choose distinct frozen matrices")
    packets = {}
    for matrix in ids:
        packet, _ = archive_matrix._load(_folder(matrices),matrix)
        catalog._select(meta, rows, packet, "qualified")
        label = str(packet["window"]["start_year"])
        require(label not in packets, "Repeated start year")
        packets[label] = (matrix,packet)
    days = sorted({day for _,packet in packets.values() for day in packet["days"]})
    codes = [row["code"] for row in rows]
    require(all(r["population"] in ("active","delisted") for r in rows), "Unknown population")
    with catalog.verified_snapshot(database, quality) as (db,(checkpoint, directory)):
        require(checkpoint == meta["checkpoint"] and
                all({k:r[k] for k in d} == d for r,d in zip(rows,directory,strict=True)),
                "Different archive or directory")
        observed,valid = _bars(db,codes,days)
    windows = {}
    for label,(matrix,packet) in sorted(packets.items()):
        ix = slice(days.index(packet["days"][0]), days.index(packet["days"][-1])+1)
        require(days[ix] == packet["days"], "Calendar mismatch")
        windows[label] = dict(matrix=matrix, **_window(packet,rows,observed[:,ix],valid[:,ix]))
    report = dict(schema=1,catalog=key,checkpoint=checkpoint,windows=windows,
                  historical_eligibility_verified=False,return_bias_estimate=None,research_authorized=False)
    return dict(report, report_sha256=digest(json_bytes(report)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("catalog")
    cli.add_argument("matrices",nargs="+")
    cli.add_argument("--folder",type=Path,default=DEFAULT_ROOT/"instrument-catalogs")
    cli.add_argument("--matrix-folder",type=Path,default=DEFAULT_ROOT/"archive-matrices")
    cli.add_argument("--database",type=Path,default=dates.DEFAULT_DATABASE)
    cli.add_argument("--quality",type=Path,default=dates.DEFAULT_QUALITY)
    args = cli.parse_args()
    print(json.dumps(audit(args.folder,args.catalog,args.matrix_folder,args.matrices,
                           args.database,args.quality),sort_keys=True,indent=2))
