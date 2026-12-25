"""Independent full-day exchange schedules, separate from the frozen trial calendar."""
import csv
from datetime import date, timedelta
import json
from pathlib import Path
import sys

from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT
from quantlab.gold_requalify import CLOSURES

CORE={"PA","AS","BR"}
SOURCES={
    "2011": "https://www.euronext.com/en/about/media/euronext-press-releases/nyse-euronext-annonce-le-calendrier-2011-de-ses-marches",
    "2012": "https://www.euronext.com/en/about/media/euronext-press-releases/nyse-euronext-announces-its-2012-holiday-calendar-and-early",
    "2013": "https://www.euronext.com/en/about/media/euronext-press-releases/nyse-euronext-announces-its-2013-holiday-calendar-and-early",
    "2014": "https://www.euronext.com/sites/default/files/press_release_trading_days_2014.pdf",
    "2016": "https://www.euronext.com/en/about/media/euronext-press-releases/euronext-announces-calendar-2016",
    "2017": "https://www.euronext.com/en/about/media/euronext-press-releases/euronext-announces-calendar-2017",
    "2018": "https://www.euronext.com/en/about/media/euronext-press-releases/euronext-announces-2018-holiday-calendar-its-cash-and",
    "2019": "https://www.euronext.com/en/about/media/euronext-press-releases/euronext-announces-2019-holiday-calendar-for-its-cash-and",
    "2020": "https://www.euronext.com/en/about/media/euronext-press-releases/euronext-announces-2020-holiday-calendar-its-cash-and"
}
HOLIDAYS={
    2011:"0422 0425 1226",
    2012:"0406 0409 0501 1225 1226",
    2013:"0101 0329 0401 0501 1225 1226",
    2014:"0101 0418 0421 0501 1225 1226",
    2016:"0101 0325 0328 1226",
    2017:"0414 0417 0501 1225 1226",
    2018:"0101 0330 0402 0501 1225 1226",
    2019:"0101 0419 0422 0501 1225 1226",
    2020:"0101 0410 0413 0501 1225",
}
CLOSED={
    "PSE":{d for _,dates in CLOSURES.values() for d in dates},
    "RO":{"2015-12-24","2015-12-31","2020-12-24","2020-12-31"},
    "BK":{"2015-05-04","2020-07-27","2020-09-04","2020-09-07"},
}
OPEN={"BK":{"2020-04-13","2020-04-14","2020-04-15"}}


NYSE = {
    2014: "0101 0120 0217 0418 0526 0704 0901 1127 1225",
    2015: "0101 0119 0216 0403 0525 0703 0907 1126 1225",
    2016: "0101 0118 0215 0325 0530 0704 0905 1124 1226",
    2017: "0102 0116 0220 0414 0529 0704 0904 1123 1225",
    2018: "0101 0115 0219 0330 0528 0704 0903 1122 1205 1225",
    2019: "0101 0121 0218 0419 0527 0704 0902 1128 1225",
    2020: "0101 0120 0217 0410 0525 0703 0907 1126 1225",
}
ICE = (
    "https://ir.theice.com/press/news-details/2013/NYSE-Euronext-Announces-2015-Holiday-Calendar-and-Early-Closings/default.aspx",
    "https://ir.theice.com/press/news-details/2014/NYSE-Group-2016-Holiday-Calendar-and-Early-Closings/default.aspx",
    "https://ir.theice.com/press/news-details/2016/NYSE-Group-Announces-2017-Holiday-and-Early-Closings-Calendar/default.aspx",
    "https://ir.theice.com/press/news-details/2018/New-York-Stock-Exchange-to-Honor-President-George-H-W-Bush/default.aspx",
    "https://ir.theice.com/press/news-details/2016/NYSE-Group-announces-2018-and-2019-holiday-and-early-closings-calendar/default.aspx",
    "https://ir.theice.com/press/news-details/2019/NYSE-Group-Announces-2020-2021-and-2022-Holiday-and-Early-Closings-Calendar/default.aspx",
)
ASX = {2020: "0101 0127 0410 0413 0608 1225 1228"}
ASX_SOURCE = "https://www.asx.com.au/content/dam/asx/markets/market-resources/t2-settlement-calendar-2020.pdf"


EU_SCHEDULES = {
    "XETRA": {2020: "0101 0410 0413 0501 0601 1224 1225 1231"},
    "MC": {2019: "0101 0419 0422 0501 1225 1226", 2020: "0101 0410 0413 0501 1225"},
}
EU_SOURCES = {
    ("XETRA", 2020): "https://www.deutsche-boerse.com/resource/blob/1665532/61d7d5f0793e20e0fb3afa4d5415b38a/data/Xetra-Handelskalender-2020.pdf#page=1",
    ("MC", 2020): "https://www.bolsasymercados.es/dam/descargas/regulacion/renta-variable/sociedad-de-bolsas/instrucciones-operativas/2019/83-19uk.pdf#page=1",
    ("MC", 2019): "https://www.bolsasymercados.es/dam/descargas/regulacion/renta-variable/sociedad-de-bolsas/instrucciones-operativas/2018/82-18-uk.pdf#page=1",
}


def holidays(market):
    if market in EU_SCHEDULES:
        return EU_SCHEDULES[market]
    return HOLIDAYS if market in CORE else {"US": NYSE, "AU": ASX}.get(market, {})


def schedule_source(market, year):
    if market in EU_SCHEDULES:
        return EU_SOURCES[market, year]
    if market == "US":
        return " ".join(ICE[n] for n in {
            2014:[0], 2015:[0,1], 2016:[1], 2017:[2], 2018:[3,4], 2019:[4], 2020:[5]
        }[year])
    return ASX_SOURCE if market == "AU" else SOURCES[str(year)]


def annual(year, market="PA"):
    if year not in holidays(market):
        raise ValueError("Unverified annual calendar")
    start=date(year,1,1)
    return {(start+timedelta(i)).isoformat() for i in range((date(year+1,1,1)-start).days)
            if (start+timedelta(i)).weekday()<5 and
            (start+timedelta(i)).strftime("%m%d") not in holidays(market)[year].split()}


def confirmed(market,day):
    if day.isoformat() in OPEN.get(market,set()):
        return False
    if day.isoformat() in CLOSED.get(market,set()):
        return True
    if day.year in holidays(market):
        return day.weekday()>=5 or day.strftime("%m%d") in holidays(market)[day.year].split()
    return False


def build(package,out):
    checked(package/"execution.json",PARENT)
    markets=json.loads((package/"execution.json").read_text())["markets"]
    out.mkdir(exist_ok=True,mode=0o700)
    with (out/"venue_years.csv").open("w") as f,(out/"calendar_delta.csv").open("w") as g:
        w,v=csv.writer(f),csv.writer(g)
        w.writerow("market year original candidate basis source".split())
        v.writerow("market day decision".split())
        for m,scope in markets.items():
            before=set(scope["days"])
            after=(before-CLOSED.get(m,set()))|OPEN.get(m,set())
            for year in range(2011,2021):
                original={x for x in before if x.startswith(str(year))}
                candidate={x for x in after if x.startswith(str(year))}
                basis,source="unverified",""
                if year in holidays(m):
                    candidate=annual(year, m)
                    basis,source="exchange schedule",schedule_source(m, year)
                elif candidate!=original:
                    basis="partial correction"
                w.writerow([m,year,len(original),len(candidate),basis,source])
                for d in sorted(original^candidate):
                    v.writerow([m,d,"closed" if d in original else "requires prices"])
                if basis!="unverified":
                    (out/f"{m}-{year}.txt").write_text("\n".join(sorted(candidate))+"\n")


if __name__=="__main__":
    build(*map(Path,sys.argv[1:]))
