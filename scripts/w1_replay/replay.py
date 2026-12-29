import duckdb, json, os, csv
from pathlib import Path
from datetime import date
from quantlab import p15_batch as p
from collections import defaultdict
from itertools import groupby
from operator import itemgetter
import numpy as np
from hashlib import sha256

if not __debug__:
    raise RuntimeError("Validation requires Python assertions enabled")
root = Path(os.environ["G"])
meta = json.loads((root / "execution.json").read_bytes())
assert sha256((root / "gold.parquet").read_bytes()).hexdigest() == meta["signals"]
db = duckdb.connect(config={"threads": 2})
db.read_parquet("panel.parquet").create_view("panel")
db.read_parquet(str(root / "gold.parquet")).create_view("old")
assert (
    db.sql(
        """select count(*) from panel p full outer join old o using(market,id,k)
 where (p.baseline is distinct from true and o.id is not null) or (p.baseline and (o.id is null or not p.old_exact or abs(p.old_adv/o.adv-1)>1e-9 or abs(p.momentum_63-o.momentum_63)>1e-8))"""
    ).fetchone()[0]
    == 0
)
db.execute(
    """create temp table population as select *,baseline and original_lines=1 and cash_flag='' b,
 isin_lines=1 and cash_flag='' and coalesce(isfinite(adv),false) a from panel"""
)
db.sql(
    """select market,currency,asset_class,year(fill) yr,countif(b) before_n,countif(a) after_n,
 countif(a and not b) gained,countif(b and not a) lost,countif(b and old_adv>=1e6) old_million,
 countif(b and old_adv>=1e6 and adv<1e6) false_admits,countif(b and old_adv<1e6 and adv>=1e6) false_rejects,
 countif(a and adv>=1e6) after_million,countif(not isfinite(adv) or adv is null) held_basis,
 countif(identity_reason='missing_or_invalid') held_identity from population group by all order by all"""
).write_csv("coverage.csv", header=True)


class Series:
    def __init__(self, arr):
        self.arr = arr

    def __contains__(self, i):
        return self.arr[i, 1] > 0

    def __getitem__(self, i):
        return tuple(map(float, self.arr[i]))


class Tape(dict):
    def __missing__(self, k):
        return {}


with open("accounts.csv", "w") as stream:
    w = csv.writer(stream)
    w.writerow(
        "market currency asset start end rule arm cagr drawdown turnover fees signature blocked".split()
    )
    for m, scope in sorted(meta["markets"].items()):
        days = scope["days"]
        assert days[-1] <= "2020-12-31"
        assert (
            sha256((root / (m + ".parquet")).read_bytes()).hexdigest()
            == scope["sha256"]
        )
        for arm in ["before", "after"]:
            before = arm == "before"
            source = (
                str(root / (m + ".parquet")) if before else "marks/" + m + "/*.parquet"
            )
            db.read_parquet(source).create_view("tape", replace=True)
            sql = (
                "select currency,asset_class,k,id,code,momentum_63,volatility_63 from old where cash_flag='' and isin_lines=1"
                if before
                else "select currency,asset_class,k,id,code,momentum_63,volatility_63 from population where a"
            )
            q = sql + " and market=? and (currency<>'USD' or adv>=1e6) order by 1,2,3,4"
            for (ccy, asset), rows in groupby(
                db.execute(q, [m]).fetchall(), itemgetter(0, 1)
            ):
                pools = defaultdict(list)
                for _, _, k, key, code, mom, vol in rows:
                    pools[k].append((key, code, mom, vol))
                ids = sorted({r[0] for a in pools.values() for r in a})
                tape = Tape()
                for key, ix, ret, px in db.execute(
                    """select id,list(i),list(ret),list(px) from tape
        where id in (select unnest(?)) group by id""",
                    [ids],
                ).fetchall():
                    arr = np.zeros((len(days), 2))
                    arr[ix, 0] = ret
                    arr[ix, 1] = px
                    tape[key] = Series(arr)
                for year in [0, *range(2011, 2021)]:
                    cfg = dict(
                        start=year or 2011,
                        end=year or 2020,
                        count=3,
                        bp=5,
                        frequency="quarterly",
                        estimate=False,
                    )
                    fills, end = p.schedule(days, cfg)
                    for rule in ("momentum_63", "volatility_63", "equal"):
                        ans = p.simulate(cfg, scope, pools, tape, rule, fills, end)
                        a = ans.get("account")
                        years = (
                            date.fromisoformat(days[end])
                            - date.fromisoformat(days[fills[0]])
                        ).days / 365.25
                        w.writerow(
                            [m, ccy, asset, days[fills[0]], days[end], rule, arm]
                            + (
                                [
                                    a["nav"] ** (1 / years) - 1,
                                    a["drawdown"],
                                    a["turnover"],
                                    a["fees"],
                                    ans["key"],
                                    "",
                                ]
                                if a
                                else [""] * 5 + [ans["reason"]]
                            )
                        )
                del tape
        print(m, flush=True)
