"""Point-in-time evidence on a retrospective ETF sample. No current ISIN backfill."""
from collections import defaultdict
from contextlib import closing
import sqlite3
import numpy as np
import duckdb

from quantlab.canonical_panel import MASTER
from quantlab.qualified_replay import checked, require
from quantlab.universe_returns import export


def decisions(edges, signal, fill):
    """Only previously published transitions may affect the next order."""
    holds = {}
    for old, new, published, effective, source in edges:
        if not published or not effective or published > signal:
            continue
        code = old if effective <= fill else new
        if code:
            holds[code] = (published, effective, source)
    return holds


def conflicts(close, ids):
    """Exact trailing quote repetitions are exposure evidence, never proof of an alias."""
    groups = defaultdict(list)
    for j in ids:
        x = close[:, j]
        if np.isfinite(x).all() and x.min() > 0 and x.min() != x.max():
            groups[x.tobytes()].append(j)
    return {j:members for members in groups.values() if len(members)>1
            and len(np.unique(close[:,members[0]]))>=20 for j in members}


def evidence(base):
    checked(base/"master-v1", MASTER)
    with closing(sqlite3.connect((base/"master-v1/master.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as con:
        edges=con.execute("""SELECT code,successor,published,effective,source FROM mappings
            WHERE market='US' AND status='dated' AND security_id=successor_security_id
            ORDER BY code""").fetchall()
        edges.extend(con.execute("""SELECT code,NULL,published,effective,evidence FROM lifecycle
            WHERE linkage='matched' AND kind IN ('liquidation','call','merger','non_fund')
            ORDER BY code"""))
        edges.extend(con.execute("""SELECT code,NULL,notice,date(last_trade,'+1 day'),source
            FROM listing_evidence WHERE notice IS NOT NULL ORDER BY code"""))
    return edges


def screen(base,root,days,codes,data,ranked):
    edges=evidence(base)
    dated, separate = {}, {}
    audit=[]
    for i,ids in ranked.items():
        signal,fill=days[i-1],days[i]
        holds=decisions(edges,signal,fill)
        dated[i]=np.array([j for j in ids if codes[j] not in holds],dtype=int)
        peers=conflicts(data["close"][i-63:i],dated[i])
        separate[i]=np.array([j for j in dated[i] if j not in peers],dtype=int)
        for j in ids:
            code=codes[j]
            pub,effective,source=holds.get(code,(None,None,None))
            audit.append((signal,fill,code,pub,effective,source,
                ",".join(sorted(codes[k] for k in peers.get(j,[]) if k!=j)),
                "dated_hold" if pub else "quote_overlap" if j in peers else "no_exclusion_evidence"))
    import pandas as pd
    frame=pd.DataFrame(audit,columns="signal fill code publication effective source peers decision".split())
    require(len(frame)==227323 and not frame.duplicated(["signal","code"]).any(),"Different control")
    with duckdb.connect() as db:
        db.register("audit",frame)
        export(db,"SELECT *,false AS certified FROM audit ORDER BY signal,code",root/"signals.parquet")
        db.read_parquet(str(base/"inputs-v4/prices.parquet")).create_view("prices")
        export(db,"""WITH tails AS (SELECT code,max(session) FILTER (WHERE valid) last_valid,
              max(session) last_row, arg_max(close_price,session) FILTER (WHERE valid) last_price,
              arg_max(close_price,session) last_mark FROM prices WHERE session<='2025-12-31'
              GROUP BY code)
            SELECT *,false AS proceeds_verified FROM tails WHERE last_valid<'2025-12-31'
              AND last_row>last_valid ORDER BY code""",root/"stale_tails.parquet")
    print(frame.decision.value_counts().to_dict(),flush=True)
    return (("dated",dated),("overlap",separate))
