"""Read a verified release. One market listing per price history, never a stitched ticker."""
from datetime import date
from pathlib import Path
import sys

import duckdb

from quantlab.canonical_panel import MASTER, attach, checked, h

PANEL="b27f54f675c769fe2038a28b6a9f406f2e09840239a9f33afc6a42d92733acf5"


def connect(base):
    doc=checked(base/"panel-v1",PANEL)
    h.require(doc["master"]==MASTER,"Different security master")
    db=duckdb.connect(config={"threads":2,"memory_limit":"1GB"})
    try:
        attach(db,base,doc["returns"])
        db.read_parquet(str(base/"panel-v1/index.parquet")).create_view("coverage")
        return db
    except BaseException:
        db.close()
        raise


def transition(db,market,code,as_of):
    """A published transition is evidence about one edge. It cannot prove a full lifespan."""
    day=date.fromisoformat(as_of)
    result=db.execute("""SELECT successor,effective,security_id,source FROM mappings
        WHERE market=? AND code=? AND status='dated' AND published<=? AND effective<=?
        AND security_id=successor_security_id""",[market,code,day,day]).fetchall()
    h.require(len(result)<=1,"Competing successors")
    return result[0] if result else None


def history(db,market,code):
    rows=db.execute("SELECT id FROM instruments WHERE market=? AND code=?",[market,code]).fetchall()
    h.require(len(rows)==1,"Missing or ambiguous price feed")
    rid=rows[0][0]
    return db.execute("""WITH series AS (
        SELECT *,lag(close_price) OVER (ORDER BY session) AS previous_close,
            sum((economic IS NULL)::INT) OVER (ORDER BY session) AS segment
        FROM daily WHERE id=?),
    returns AS (
        SELECT s.*,r.reason AS flag,CASE WHEN s.action=1 AND a.events=1 THEN a.amount END AS cash,
            CASE WHEN s.action=2 AND a.events=1 THEN a.amount END AS share_factor,
            CASE WHEN economic IS NOT NULL THEN close_price/previous_close-1 END AS raw_return
        FROM series s JOIN reasons r USING(status)
        LEFT JOIN (SELECT * FROM actions WHERE id=?) a ON a.ex_date=s.session)
    SELECT i.market,i.code,i.listing_id,i.security_id AS directory_security_id,
        i.identity_status,i.identity_reason,i.currency,i.observed_at,t.*,
        CASE WHEN economic IS NOT NULL THEN
            CASE WHEN action=2 THEN economic ELSE raw_return END END AS split_only_return,
        CASE WHEN economic IS NOT NULL AND action=1 AND previous_close>cash
            THEN close_price/(previous_close-cash)-1 END AS backward_cash_return,
        CASE WHEN economic IS NOT NULL THEN
            100*product(1+economic) OVER (PARTITION BY segment ORDER BY session) END AS segment_index,
        (vendor-economic)*10000 AS difference_bp,false AS research_authorized
    FROM returns t JOIN instruments i USING(id) ORDER BY session""",[rid,rid]).fetchdf()


if __name__=="__main__":
    base,market,code=sys.argv[1:]
    with connect(Path(base)) as db:
        history(db,market,code).to_csv(sys.stdout,index=False)
