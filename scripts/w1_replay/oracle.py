import os, duckdb as d, pandas as pd, json, numpy as np
from datetime import date
from pathlib import Path

if not __debug__:
    raise RuntimeError("Verification requires Python assertions enabled")
g = Path(os.environ["G"])
days = json.load(open(g / "execution.json"))["markets"]
a = pd.read_csv("accounts.csv")
cols = ["market", "currency", "asset", "start", "end", "rule"]
both = a[a.cagr.notna()].groupby(cols).filter(lambda x: len(x) == 2)
c = d.connect(config={"threads": 2})
error = np.zeros(4)
for (market, arm), runs in both.groupby(["market", "arm"]):
    prior = arm == "before"
    src = str(g / "gold.parquet") if prior else "panel.parquet"
    pool = c.execute(
        f"""select id,k,asset_class,currency,momentum_63,volatility_63 from '{src}' where market=?
 and cash_flag='' and isin_lines=1 and isfinite(adv) and (currency!='USD' or adv>=1000000)""",
        [market],
    ).df()
    cal = days[market]["days"]
    for row in runs.itertuples():
        start, end = cal.index(row.start), cal.index(row.end)
        picks = pool[
            (pool.asset_class == row.asset)
            & (pool.currency == row.currency)
            & pool.k.between(start, end)
        ]
        order = {}
        for k, b in picks.groupby("k"):
            if cal[k][5:7] not in ["01", "04", "07", "10"]:
                continue
            if row.rule != "equal":
                b = b.sort_values(
                    [row.rule, "id"], ascending=[row.rule == "volatility_63", True]
                ).head(3)
            order[k] = set(b.id)
        assert len(order) == (int(row.end[:4]) - int(row.start[:4]) + 1) * 4
        ids = sorted(set.union(*order.values()))
        path = (
            str(g / (market + ".parquet"))
            if prior
            else "marks/" + market + "/*.parquet"
        )
        bars = c.execute(
            f"""select id,i,ret from '{path}' where i between ? and ? and id in (select unnest(?))""",
            [start, end, ids],
        ).df()
        returns = (
            bars.pivot(index="i", columns="id", values="ret")
            .reindex(index=range(start, end + 1), columns=ids)
            .to_numpy()
        )
        h = np.zeros(len(ids))
        nav = peak = 1.0
        cost = traded = dd = 0.0
        for i in range(start, end + 1):
            if i > start:
                h *= 1 + np.where(h > 0, returns[i - start], 0)
                nav = h.sum()
            if i in order:
                w = np.array([key in order[i] for key in ids], dtype=float) / len(
                    order[i]
                )
                net = nav
                for _ in range(12):
                    gross = np.abs(w * net - h).sum()
                    net = nav - gross * 0.0005
                if i > start:
                    traded += 0.5 * gross / nav
                cost += gross * 0.0005
                nav = net
                h = w * nav
            peak = max(nav, peak)
            dd = max(dd, 1 - nav / peak)
        years = (
            date.fromisoformat(row.end) - date.fromisoformat(row.start)
        ).days / 365.25
        error = np.maximum(
            error,
            np.abs(
                np.array([nav ** (1 / years) - 1, dd, traded / years, cost])
                - [row.cagr, row.drawdown, row.turnover, row.fees]
            ),
        )
        assert max(error) < 1e-8 and np.isfinite(error).all(), (row, error)
    print(market, arm, len(runs), flush=True)
print(len(both), error)

if not len(both) or both.duplicated(cols + ["arm"]).any():
    raise ValueError("Missing or duplicate matched legs")
paired = both[ both.arm == "before" ].merge(
    both[both.arm == "after"], on=cols, suffixes=("_before","_after"), validate="1:1"
)
for k in ("cagr","drawdown","turnover","fees"):
    paired[k+"_change"] = paired[k+"_after"] - paired[k+"_before"]
paired.to_csv("matched_flat.csv", index=False)
