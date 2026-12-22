"""Partial listing and winding-up evidence for retrospective sensitivity analysis."""
from typing import NamedTuple

SEC = "https://www.sec.gov/Archives/edgar/data/"
ISHARES = "https://www.ishares.com/us/products/closed-funds/updates"
CREDIT = SEC+"1053092/000095010320012116/dp130733_ex9901.htm"
PRO = "https://www.proshares.com/etf-announcements/announcement-regarding-proshares-etf-lineup-081419"
HOLDRS = SEC+"1137360/000093041311008012/c67045_ex-a5m.htm"
# Earliest supported exchange session for this product. None means no verified upgrade.
START = {
    "TIER": ("2025-06-26","https://investors.troweprice.com/news-releases/news-release-details/"
             "t-rowe-price-adds-two-new-international-equity-etfs-its"),
    "ZCSH": (None, SEC+"1720265/000119312526104253/zcsh-20251231.htm"),
    "GBTC": ("2024-01-11", SEC+"1588489/000119312524043678/d736998d10k.htm"),
    "ETHE": ("2024-07-23", SEC+"1725210/000095017024085501/etheeth_press_release_7.htm"),
    "GDLC": ("2025-09-19", SEC+"1729997/000119312525208899/gdlc_press_release_9.19.htm"),
    "OBTC": (None, SEC+"1767057/000164117225022456/R9.htm"),
    **{s:("2011-12-21",HOLDRS) for s in "BBH SMH OIH PPH RTH RKH".split()}
}
# Exclude from decisions after the public notice. Never infer a payout from delisting.
NOTICE = {
    "TVIX":("2020-06-22","2020-07-02",CREDIT),
    "DGAZ":("2020-06-22","2020-07-10",CREDIT),
    **{s:("2019-06-05",None,PRO) for s in ("GDXX","GDXS","WYDE")}
}


class Outcome(NamedTuple):
    code: str
    last_trade: str
    distribution_or_termination: str
    final_rate: str | None
    source: str
    announced: str | None = None


def outcomes():
    # Issuer's final distribution rate, not necessarily the liquidation component alone.
    for row in """IBDD 2023-03-30 2023-04-06 26.591409
WPS 2024-08-12 2024-08-15 27.040026
IBDQ 2025-12-15 2025-12-18 25.137192
IBMN 2025-12-01 2025-12-04 26.741310
FM 2025-01-06 2025-01-09 27.234261
IBDP 2024-12-16 2024-12-19 25.155495
IAUF 2024-08-12 2024-08-15 63.129929
IBDO 2023-12-15 2023-12-22 25.332266
IBTD 2023-12-15 2023-12-22 24.763533
IBML 2023-12-01 2023-12-08 25.552626
EWGS 2023-10-30 2023-11-02 52.367555
IBDN 2022-12-15 2022-12-21 25.063406
IBMK 2022-12-01 2022-12-07 25.923043
ICOL 2022-08-22 2022-08-25 9.037141
IBDM 2021-12-15 2021-12-20 24.730166
IBMJ 2021-12-01 2021-12-06 25.584309""".splitlines():
        yield Outcome(*row.split(),ISHARES)
    for suffix,notice,last,end,document in [
        ("L","2021-12-01","15","17","000119312521345449/d256005d497.htm"),
        ("M","2022-12-01","15","19","000119312522295843/d427902d497k.htm"),
        ("N","2023-12-01","15","19","000119312523286816/d615908d497.htm"),
        ("O","2024-11-29","13","17","000119312524267883/d941760d497k.htm"),
        ("P","2025-12-01","15","17","000119312525303867/d16519d497k.htm")]:
        for prefix in ("BSC","BSJ"):
            month = notice[:4]+"-12-"
            yield Outcome(prefix+suffix,month+last,month+end,None,SEC+"1657201/"+document,notice)


def permitted(code, prior, first, reset=True):
    if code in NOTICE and NOTICE[code][0] <= prior:
        return False
    if code not in START:
        return True
    start = START[code][0]
    return start is not None and start <= (first if reset or code=="TIER" or START[code][1]==HOLDRS else prior)


GLOBAL_X = "https://www.prnewswire.com/news-releases/global-x-etfs-to-liquidate-19-etfs-302039841.html"
GLOBAL_IDS = dict(CHIC="37950E804",CHIH="37954Y541",CHIR="37960A685",CHIS="37954Y558",
                  CHIX="37950E606",PAK="37954Y335",POTX="37954Y145")


def followup(records,directory):
    """Reconcile directory and observed trading dates independently of the replay."""
    more = {item.code:item for item in outcomes()}
    for s in GLOBAL_IDS:
        more[s] = Outcome(s,"2024-02-16","2024-02-23",None,GLOBAL_X,"2024-01-19")
    result = {}
    for record in records:
        if record["stage"]!="ends_early":
            continue
        s = record["code"]
        item = more.get(s)
        if item is None:
            continue
        row = directory[s]
        if not row["isin"] or row["identities"]!=1 or (
                s in GLOBAL_IDS and row["isin"][2:-1]!=GLOBAL_IDS[s]):
            status = "check_identity"
        elif record["last_usable"]!=item.last_trade:
            status = "check_final_bar"
        else:
            status = "final_rate" if item.final_rate else "scheduled_termination"
        result[s] = dict(item._asdict(),status=status,observed=record["last_usable"],isin=row["isin"])
    return result
