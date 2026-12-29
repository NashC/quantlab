"""Frozen canonical ETF columns for Studio's fixed-universe research workflows."""
from collections import Counter

import duckdb
import numpy as np

from quantlab.archive_qualification import _blocked, _classification
from quantlab.canonical_backtest import attach, checked, INPUTS, matrix, PANEL
from quantlab.historian import require
from quantlab.rolling_universe import eligible


def identity(base):
    require(checked(base/"inputs-v4", INPUTS)["parent"] == PANEL, "Wrong engine")
    return dict(checkpoint={"canonical_panel": PANEL}, pin=INPUTS)


def screen(db, days, emit):
    names = db.execute("""SELECT code,venue,currency,isin,identity_status,coalesce(n,0)
        FROM universe LEFT JOIN (SELECT code,count(*) n FROM prices
        WHERE session BETWEEN ? AND ? GROUP BY code HAVING NOT bool_or(recovered)) USING(code) ORDER BY code""",
        [days[0], days[-1]]).fetchall()
    counts = Counter(row[3] for row in names)
    records, pending = [], {}
    for code, venue, currency, isin, status, n in names:
        row = dict(code=code, venue=venue or "", state="BLOCKED", reasons=[], warnings=[],
                   name="", asset_class=_classification(dict(code=code,venue=venue,currency=currency,isin=isin,identities=1), days[-1])["asset_class"])
        records.append(row)
        reason = _blocked(dict(code=code, venue=venue, currency=currency, isin=isin,
                               identities=1, observed=n), counts, days)
        if reason or status == "quarantine" or n != len(days):
            row["reasons"].append(reason or ("Identity quarantine" if status == "quarantine"
                                               else "Unexpected session count"))
        else:
            pending[code] = row
    codes = list(pending)
    for offset in range(0, len(codes), 512):
        batch = codes[offset:offset+512]
        data, flags = matrix(db, days, batch)
        good = set(eligible(data, len(days), len(days)-1))
        for j, code in enumerate(batch):
            row = pending[code]
            volume = data["dollars"][:, j]
            if (j not in good or not np.isin(flags[:, j], [9, 10, 11]).all()
                    or not np.isfinite(data["close"][:, j]).all()
                    or not (np.isfinite(volume) & (volume > 0)).all()):
                row["reasons"].append("Incomplete or unreconciled canonical path")
                continue
            values = data["ret"][:, j]
            levels = np.cumprod(1+values)
            rows = [dict(date=days[0], total_return=None, total_index=1)]
            rows.extend(dict(date=d, total_return=r, total_index=l, dollar_volume=v)
                        for d, r, l, v in zip(days[1:], values, levels, volume))
            emit(code, rows)
            row["state"] = "READY"
    return records


def qualify(base, days, emit):
    with duckdb.connect(config={"threads": 2, "memory_limit": "1GB"}) as db:
        attach(db, base)
        records = screen(db, days, emit)
    return dict(checkpoint={"canonical_panel": PANEL}, bundle_sha256=INPUTS,
                instruments=records, research_authorized=False)
