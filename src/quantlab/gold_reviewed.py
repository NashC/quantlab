"""Small, reviewed ex-date supplement for the pinned discovery vintage."""
from hashlib import sha256
import json

from quantlab.gold_lab import checked

PARENT = "7db23ecc4849dfed3f0fe0ef5aecc271d8423ee4a4a677b43951069bc3184767"
TAPE = "a2239c8d91dc154ee3f9ee7d376b080fa1683964f9bfa34aa64f52d41a3a40f3"
# Market, price receipt, symbol, share class, currency, ex-date, gross amount, references.
EVENTS = (
    ("AS",402781,"DSM","NL0000009827","EUR","2018-05-11",1.27,
     ["https://our-company.dsm-firmenich.com/en/our-company/news/press-releases/legacy-archive/2018/11-18-final-dividend-2017-royal-dsm.html"]),
    ("AS",402979,"ORDI","NL0000440584","EUR","2017-05-04",0.02,
     ["https://a.storyblok.com/f/179392/x/d952092a69/notulen-ava-ordina-2-mei-2017.pdf#page=13"]),
    ("AS",402979,"ORDI","NL0000440584","EUR","2019-04-08",0.05,
     ["https://a.storyblok.com/f/179392/x/30f1ab65a1/final-minutes-agm-ordina-4-april-2019.pdf#page=11"]),
    ("OL",560797,"SRBNK","NO0010631567","NOK","2013-04-26",1.50,
     ["https://www.sparebank1.no/content/dam/SB1/bank/sor-norge/english/about-us/investor/general_meetings/Innkalling%20generalforsamling%2025.04.13%20engelsk%2C0.pdf#page=3",
      "https://www.sparebank1.no/content/dam/SB1/bank/sor-norge/om-oss/Investor/Rapporter/2013/arsrapport/Annual%20report%202013%2C0.pdf#page=43"]),
)


def snapshot(parent, directory):
    if parent != PARENT:
        raise ValueError("Cash review requires the original discovery release")
    checked(directory/"sensitivity.parquet", TAPE)
    return sha256(json.dumps([parent,TAPE,EVENTS,"gross-ex-date-v1"]).encode()).hexdigest()


def reviewed(db, directory, market, days):
    """Caller has checked both signal and overlay hashes. No fill privileges."""
    db.read_parquet(str(directory/"sensitivity.parquet")).create_view("reviewed_cash",replace=True)
    returns, notes = {}, {}
    for venue,key,code,isin,unit,day,cash,sources in EVENTS:
        if venue!=market:
            continue
        i = days.index(day)
        rows = db.execute("""select m.px,m.prior_px,m.ret from reviewed_cash m
            join tape t on t.id=m.id and t.i=m.i-1 and t.px=m.prior_px
            where m.market=? and m.id=? and m.i=? and m.ex_date::date=? and m.amount=?
            and m.px>0 and m.prior_px>0 and isfinite(m.ret) and m.ret> -1
            and (select count(distinct (code,isin,currency,asset_class)) from gold g
                 where g.id=m.id and g.market=m.market)=1
            and exists (select 1 from gold g where g.id=m.id and g.market=m.market
                         and g.code=? and g.isin=? and g.currency=? and g.asset_class='Common Stock')
            and not exists (select 1 from tape where id=m.id and i=m.i)""",
            [market,key,i,day,cash,code,isin,unit]).fetchall()
        if len(rows)!=1 or (key,i) in returns:
            raise ValueError("Unmatched reviewed distribution")
        px,prior,ret = rows[0]
        if not abs((px+cash)/prior-1-ret)<1e-12:
            raise ValueError("Reviewed return mismatch")
        returns[key,i] = ret
        notes[key,i] = dict(code=code,isin=isin,day=day,amount=cash,currency=unit,sources=sources)
    return returns,notes
