"""Build an offline discovery package from immutable Worker 3 handoff panels."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

import duckdb

from quantlab import gold_review, gold_universe


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def compile_review(root, out):
    with duckdb.connect(config={"threads": 2, "memory_limit": "1600MB"}) as db:
        us = root / "breadth-v14"
        db.read_parquet(str(us / "ratings.parquet")).create_view("ratings")
        gold_universe.read_csv(db, us / "directory.csv", "us_directory")
        gold_review.build(db, root)
        db.sql("from queue order by member_single desc,single_blocker desc,affected desc,id,session").write_csv(
            str(out / "review.csv"), header=True)
        db.sql("""select * from blockers order by id,k,session""").write_parquet(str(out / "blockers.parquet"))
        db.sql("from peer_review order by id,k,other").write_parquet(str(out / "peers.parquet"))
        db.sql("""select * from silver order by id,k""").write_parquet(str(out / "silver.parquet"))
        db.sql("""select asset_class,grade,reason,member,count(*) as months from ratings
                  group by all order by all""").write_csv(str(out / "grades.csv"), header=True)
        return dict(zip(["exceptions", "single", "member_single"],
                        db.sql("select count(*), sum(single_blocker),sum(member_single) from queue").fetchone()))


def compile_universe(root, out):
    with duckdb.connect(config={"threads": 2, "memory_limit": "1600MB"}) as db:
        gold_universe.load(db, root)
        if ("basis_version" not in db.sql("from ratings").columns or
                db.sql("from ratings where basis_version is distinct from 'as-traded-v1' limit 1").fetchone()):
            raise ValueError("Rebuild ratings with as-traded shares or use the frozen W1 replay")
        gold_universe.features(db, root)
        if db.sql("select count(*) from gold anti join eligible using(market,id,k)").fetchone()[0]:
            raise ValueError("Unreconciled Gold signals")
        db.sql("from eligible order by market,fill,id").write_parquet(str(out / "gold.parquet"))
        db.sql("""select market,asset_class,currency,fill,count(*) as listings,
                  count(distinct isin) as identifiers,countif(cash_flag!='') as cash_review,
                  countif(global_isin_lines>1) as cross_listed,countif(isin_lines=0) as unkeyed
                  from eligible group by all order by all""").write_csv(str(out / "depth.csv"), header=True)
        return dict(zip(["months","markets","listings","cash_review","security_months","unkeyed"],
                        db.sql("""select count(*),count(distinct market),count(distinct (market,id)),
                        countif(cash_flag!=''),count(distinct (isin,year(fill),month(fill)))
                        filter(where length(isin)=12),countif(isin_lines=0) from eligible""").fetchone()))


def build(root, out):
    start = perf_counter()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    with ThreadPoolExecutor(2) as pool:
        tasks = [pool.submit(fn, root, out) for fn in (compile_review, compile_universe)]
        review, coverage = [t.result() for t in tasks]
    files = {f.name: digest(f) for f in sorted(out.iterdir())}
    manifest = {"version": 1, "scope": "Worker 3 47c295a, discovery only through 2020-12-31",
                "coverage": coverage, "review": review, "sha256": files}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(coverage, review, round(perf_counter()-start, 2), "seconds")


def ranked_signals(folder, market, asset, currency, first, last, *, metric="momentum_63",
                   members=False, unique=True, include_cash_review=False):
    """Return a dated local ranking. Do not imply trade or terminal marks are available."""
    from datetime import date

    metrics = {"momentum_63", "momentum_126", "momentum_252", "volatility_63"}
    if metric not in metrics or market not in gold_universe.CAL or asset not in {"Common Stock", "ETF"}:
        raise ValueError("Invalid discovery scope")
    if not date(2011, 1, 1) <= date.fromisoformat(first) <= date.fromisoformat(last) <= date(2020, 12, 31):
        raise ValueError("Outside discovery")
    if members and (market != "US" or asset != "Common Stock"):
        raise ValueError("Membership screen applies to US stocks only")
    manifest = json.loads((folder / "manifest.json").read_text())
    file = folder / "gold.parquet"
    if manifest["version"] != 1 or manifest["sha256"]["gold.parquet"] != digest(file):
        raise ValueError("Gold snapshot changed")
    order = "asc" if metric == "volatility_63" else "desc"
    with duckdb.connect(config={"threads": 2}) as db:
        db.read_parquet(str(file)).create_view("gold")
        return db.execute(f"""select *, row_number() over(partition by fill order by {metric} {order},id) as position_rank
            from gold where market=? and asset_class=? and currency=? and fill between ?::date and ?::date
            and signal<fill and (not ? or us_member) and (not ? or isin_lines=1)
            and (? or cash_flag='') order by fill, position_rank""",
            [market, asset, currency, first, last, members, unique, include_cash_review]).df()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frozen_history", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.frozen_history, args.output)
