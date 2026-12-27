"""Check every completed endpoint account via fixed-point fees and export the comparison list."""
import csv
from datetime import date
from decimal import Decimal as D
import json
from pathlib import Path
import sys


def verify(a, p):
    if "block" in a:
        return
    nav = peak = D(1)
    fees = dd = turnover = D(0)
    positions = {}
    assert len(a["path"])==4
    for row in a["path"]:
        start = nav
        factors = {key:multiple for key,route,multiple in row["holdings"]}
        assert len(factors)==p["count"]
        for _ in range(12):
            weight = nav/len(factors)
            cost = sum(abs(positions.get(k,0)-(weight if k in factors else 0))
                       for k in positions.keys()|factors.keys())*p["bp"]/10000
            nav = start-cost
        assert abs(cost-row["cost"])<D("1e-10")
        if positions:
            turnover += cost*5000/(p["bp"]*start)
        fees += cost
        positions = {k:nav*v/len(factors) for k,v in factors.items()}
        nav = sum(positions.values())
        peak = max(peak,nav)
        dd = max(dd,1-nav/peak)
        assert abs(nav-row["nav"])<D("1e-10")
        assert abs(nav/start-1-row["net_return"])<D("1e-10")
    assert abs(nav-a["nav"])<D("1e-10") and abs(fees-a["fees"])<D("1e-10")
    days = (date.fromisoformat(a["path"][-1]["end"])-date.fromisoformat(a["path"][0]["start"])).days
    assert abs(turnover*D("365.25")/days-a["turnover"])<D("1e-10")
    assert abs(dd-a["quarter_end_drawdown"])<D("1e-10")


if __name__=="__main__":
    data = json.loads(Path(sys.argv[1]).read_bytes(),parse_float=D)
    rows = []
    for result in data["comparisons"]:
        p = result["plan"]
        for label,accounts in result["scenarios"].items():
            for a in accounts:
                verify(a,p)
            complete = all("nav" in a for a in accounts)
            for a in accounts:
                assert a["status"] == ("blocked" if "block" in a else "review" if a["review"] else "screened")
            rows.append([p["market"],p["asset"],p["currency"],p["start"],label,complete,
                         *[a["status"] for a in accounts],
                         *[" | ".join(a["review"]) for a in accounts],
                         *[a.get("block","") for a in accounts],
                         *[a["nav"]-1 if complete else "" for a in accounts],
                         *[a["quarter_end_drawdown"] if complete else "" for a in accounts]])
    assert len(rows)==494*4
    for label,count in data["pairs"].items():
        assert sum(r[4]==label and r[5] for r in rows)==count
        assert sum(r[4]==label and r[6:8]==["screened","screened"] for r in rows)==data["screened"][label]
    with open(sys.argv[2],"x",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow("market asset currency year scenario complete momentum_status low_vol_status momentum_flags low_vol_flags momentum_block low_vol_block momentum_net_return low_vol_net_return momentum_quarter_end_drawdown low_vol_quarter_end_drawdown".split())
        writer.writerows(rows)
    print(len(rows),"scenario comparisons verified")
