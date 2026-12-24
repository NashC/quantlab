"""Matched daily paths for the discovery comparison. No assumed risk-free series."""
import numpy as np

from quantlab.historian import require


def compare(account, fee_bp):
    days = account["days"]
    require(len(days)>2 and days==sorted(set(days)) and days[-1]<="2020-12-31",
            "Expected ordered discovery sessions through 2020")
    require("strategy" in account["accounts"] and account["accounts"].keys()==account["wealth"].keys(),
            "Missing or unmatched comparison account")
    rows, paths = [], {}
    for model,a in account["accounts"].items():
        path = np.asarray(account["wealth"][model],dtype=float)
        require(path.shape==(len(days),) and np.isfinite(path).all() and (path>0).all()
                and abs(path[-1]-a["ending_wealth"])<1e-7, "Expected aligned net wealth")
        paths[model] = path
        daily = path[1:]/path[:-1]-1
        rows.append(dict(model=model,start=days[0],end=days[-1],fee_bp=fee_bp,
                         cagr=a["cagr"],drawdown=a["max_drawdown"],turnover=a["turnover"],
                         volatility=float(daily.std(ddof=1)*np.sqrt(252)),cost=a["cost"]))
    strategy = paths["strategy"]
    for row in rows:
        base = paths[row["model"]]
        active = strategy[1:]/strategy[:-1]-base[1:]/base[:-1]
        tracking = float(active.std(ddof=1)*np.sqrt(252))
        row.update(tracking_error=tracking,net_gap=float(strategy[-1]-base[-1]),
                   fee_gap=account["accounts"]["strategy"]["cost"]-row["cost"],
                   information_ratio=float(active.mean()*252/tracking) if tracking>1e-12 else None)
        if len(days)>63:
            gaps = strategy[63:]/strategy[:-63]-base[63:]/base[:-63]
            worst = int(gaps.argmin())
            row.update(worst_start=days[worst],worst_end=days[worst+63],
                       worst_gap=float(gaps[worst]),lagging=int((gaps<0).sum()),windows=len(gaps))
    return rows
