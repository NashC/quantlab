"""Read-only D3 checks on normalized US ETF prices, including reviewed exclusions.

Counts describe affected tickers in the requested scope. A gap at a boundary
can be a listing event. Shared internal gaps and flat closes are review leads.
No finding inserts a price, removes a row or authorizes historical use.
"""
from collections import Counter
from datetime import date, timedelta

import duckdb
import numpy as np

from quantlab import explore, explore_inputs, world_clean_dataset as clean
from quantlab import world_quality, world_trade_dates as dates
from quantlab.historian import require


_STALE = 10
_KEYS = ("no_rows", "leading_gap", "trailing_gap", "internal_gap", "single_gap",
         "shared_gap", "duplicate", "extra", "invalid_price", "invalid_volume", "stale")
_FIELDS = ("open_price", "high", "low", "close_price", "adjusted_close", "volume")


def _pin_rows(histories):
    columns = [[] for _ in range(2 + len(_FIELDS))]
    for i, history in enumerate(histories):
        # Include the original excluded rows to compare like with like in DuckDB.
        originals = [entry["original"] for entry in history["exclusions"]]
        for bar in history["prices"] + originals:
            columns[0].append(i)
            columns[1].append(bar["session"])
            for target, field in zip(columns[2:], _FIELDS, strict=True):
                target.append(bar[field])
    fields = ", ".join(f"unnest(?::DECIMAL(38,16)[]) AS {name}" for name in _FIELDS)
    return f"SELECT unnest(?::INT[]) AS i, unnest(?::DATE[]) AS session, {fields}", columns


def _rows(db, days, codes, histories):
    """Stream columnar results without an archive-wide sort or Cartesian join."""
    if histories is not None:
        query, args = _pin_rows(histories)
    else:
        query = """
            SELECT i, p.* FROM receipts r JOIN prices p USING(id)
            JOIN (SELECT unnest(?::VARCHAR[]) AS code, generate_subscripts(?::VARCHAR[],1)-1 AS i)
            USING(code) WHERE r.market='US' AND r.kind='eod'
        """
        args = [codes, codes]
    cursor = db.execute(f"""
        WITH bars AS ({query})
        SELECT i::INT AS fund, session - ?::DATE AS offset_days,
               hash(close_price) AS close_key,
               (low>0 AND low<=open_price AND low<=close_price AND high>=open_price
                AND high>=close_price AND adjusted_close>0) IS NOT TRUE AS bad_price,
               (volume>0) IS NOT TRUE AS bad_volume
        FROM bars WHERE session BETWEEN ? AND ?
    """, [*args,days[0],days[0],days[-1]])
    while True:
        chunk = cursor.fetch_df_chunk(64)
        if not len(chunk):
            return
        yield chunk


def _scan(db, days, codes, histories=None):
    first = date.fromisoformat(days[0])
    calendar = np.array([(date.fromisoformat(d)-first).days for d in days])
    width = int(calendar[-1]) + 1
    sessions = np.zeros(width, dtype=bool)
    sessions[calendar] = True
    # Count all rows, including weekends. Invalid duplicates must be visible
    # regardless of scan order. Only unique valid closes enter the stale check.
    shape = (len(codes), width)
    count = np.zeros(shape, dtype=np.uint32)
    flags = np.zeros(shape, dtype=np.uint8)
    closes = np.zeros(shape, dtype=np.uint64)
    for chunk in _rows(db,days,codes,histories):
        ix = (chunk.fund.to_numpy(),chunk.offset_days.to_numpy())
        np.add.at(count,ix,1)
        np.bitwise_or.at(flags,ix,chunk.bad_price.to_numpy(dtype=np.uint8)
                         + 2*chunk.bad_volume.to_numpy(dtype=np.uint8))
        closes[ix] = chunk.close_key.to_numpy()

    findings = {}
    totals = dict.fromkeys(_KEYS,0)
    shared = Counter()
    isolated = Counter()
    gaps = {}
    for i, code in enumerate(codes):
        present = np.flatnonzero(count[i,calendar])
        if len(present)>1:
            interior = np.flatnonzero(count[i,calendar[present[0]:present[-1]+1]]==0) + present[0]
            if interior.size:
                gaps[code] = interior
                shared.update(interior)
                if len(present)==len(days)-1:
                    isolated.update(interior)

    for i, code in enumerate(codes):
        messages = []
        def note(key, message):
            totals[key] += 1
            messages.append(message)

        observed = count[i,calendar]
        present = np.flatnonzero(observed)
        if not len(present):
            note("no_rows","No expected sessions. Check listing span and price delivery.")
        else:
            if len(present)==len(days)-1:
                totals["single_gap"] += 1
            if present[0]:
                note("leading_gap",f"Missing first {present[0]} sessions. Verify inception before {days[present[0]]}.")
            if present[-1] < len(days)-1:
                note("trailing_gap",f"Missing final {len(days)-1-present[-1]} sessions. Check exit or feed after {days[present[-1]]}.")
            if code in gaps:
                missing = gaps[code]
                note("internal_gap",f"Check {missing.size} internal gap(s) from {days[missing[0]]}.")
                common = max(missing,key=shared.get)
                if shared[common]>1:
                    text = f"Compare {days[common]} across {shared[common]} affected histories."
                    if len(present)==len(days)-1 and isolated[common]>1:
                        text += f" {isolated[common]} lack only this session."
                    note("shared_gap",text)

        for mask, key, label in (
            (count[i]>1, "duplicate", "Reconcile duplicate dates"),
            ((count[i]>0)&~sessions, "extra", "Check off-calendar dates"),
            (flags[i]&1, "invalid_price", "Review invalid prices"),
            (flags[i]&2, "invalid_volume", "Review invalid volume"),
        ):
            bad = np.flatnonzero(mask)
            if bad.size:
                start = first + timedelta(days=int(bad[0]))
                note(key, f"{label} on {bad.size} date(s) from {start}.")

        valid = (observed==1)&(flags[i,calendar]==0)
        prices = closes[i,calendar]
        same = valid[1:]&valid[:-1]&(prices[1:]==prices[:-1])
        boundaries = np.flatnonzero(np.r_[True,~same,True])
        runs = np.diff(boundaries)
        longest = runs.argmax()
        if runs[longest]>=_STALE:
            note("stale",f"Check {runs[longest]} unchanged closes from {days[boundaries[longest]]}.")
        if messages:
            findings[code] = messages
    return dict(codes=codes, findings=findings, summary=dict(totals,listings=len(codes),flagged=len(findings)))


def audit(source,days):
    """Audit the full calendar including warm-up on a private snapshot or verified pin."""
    require(type(days) is list and len(days)>=2 and days==explore.sessions_for(
        date.fromisoformat(days[0]),date.fromisoformat(days[-1])), "Expected exact XNYS calendar")
    if "bundle" in source:
        require(set(source)<={"bundle","handoff_sha256"}, "Use only one archive source")
        data,_ = explore_inputs.read_bundle(**source)
        funds = sorted((h for h in data["histories"] if h["market"]=="US" and
                        h["listing"]["asset_class"]=="ETF"),key=lambda h:h["code"])
        codes = [h["code"] for h in funds]
        require(len(set(codes))==len(codes), "Duplicate ETF addresses")
        with duckdb.connect(":memory:",config=clean.CONFIG) as db:
            return dict(checkpoint=data["checkpoint"],**_scan(db,days,codes,funds))
    require(set(source)=={"database","quality"}, "Expected database and matching quality report")
    report = world_quality.read_snapshot(source["quality"])["report"]
    require(report["report_version"]==world_quality.VERSION and report["research_authorized"] is False,
            "Unsupported quality report")
    with duckdb.connect(str(source["database"]),read_only=True,config=clean.CONFIG) as db:
        db.begin()
        checkpoint = dates.verified_checkpoint(db,report)
        lineage,_ = world_quality.receipt_lineage(db,through=checkpoint["responses"])
        require(lineage==report["checkpoint"]["receipt_lineage_sha256"], "Different receipt history")
        checkpoint["receipt_lineage_sha256"] = lineage
        codes = [row[0] for row in db.execute("""
            SELECT DISTINCT code FROM listings WHERE market='US' AND addressable
            AND asset_class='ETF' ORDER BY code
        """).fetchall()]
        return dict(checkpoint=checkpoint,**_scan(db,days,codes))
