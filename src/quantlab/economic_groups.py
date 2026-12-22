"""Reviewable exposure buckets. Each product contributes to at most one primary bucket."""
import re

from quantlab import mandate_history
from quantlab.historian import require

# Sector and country families deliberately group related, nonidentical indexes.
FAMILIES = """
TSLA TSLL TSLT TSLR TSL TSLP TSLY TSLS TSLQ TSDD
NVDA NVDL NVDU NVDX NVDY NVDD NVDQ
META FBL METU METD FBY
COIN CONL CONY CONI
AMZN AMZU AMZD AMZY AMZZ
AVGO AVGX AVL
GOOGL GGLL GOOX GGLS GOOL
AAPL AAPB AAPU AAPD APLY
PLTR PTIR PLTY PLTU
MSFT MSFU MSFD MSFO
NFLX NFLY NFLP
MSTR MSTY MSTU MSTX
BABA BABX
bitcoin BTC BITO BITC BITU BITX BTCL ARKA XBTF DEFI MAXI GBTC IBIT FBTC HODL EZBC ARKB BRRR BITB BTCO BTCW BITI
ether ETH ETHE ETHA FETH ETHU
crypto_equity WGMI BKCH FDIG BITQ SATO CRPT DAPP IBLC BLOK STCE
sp500 SPY IVV VOO SPLG SPYM SSO SH SDS SPXL UPRO SPXU SPXS SPDN SPYU
nasdaq100 QQQ QQQM QLD TQQQ PSQ QID SQQQ
dow DIA UDOW DDM DOG SDOW DXD
small_us SAA IWM UWM TNA TZA TWM URTY SRTY RWM
mid_us MDY IJH MVV UMDD MIDU MZZ
technology XLK VGT IYW ROM TECL TECS REW FTEC IGM
semis SOXL SOXS SOXX SMH XSD USD PSI SSG
financials XLF FAS FAZ UYG FINU SKF IYG VFH
banks KRE DPST KBE KBWB IAT QABA
industrial XLI DUSL UXI VIS
health XLV CURE IYH RXL VHT FHLC
biotech IBB BIB BIS XBI LABU LABD PBE FBT BBH BBC BBP SBIO
pharma XPH PJP IHE PPH
housing NAIL ITB XHB PKB
retail RETL XRT RTH PMR
discretionary XLY WANT VCR IYC FDIS SCC
staples XLP VDC IYK SZK
utilities XLU IDU VPU UTSL UPW FUTY FXU PUI
us_real_estate VNQ IYR DRN DRV URE REK SRS SCHH USRT XLRE FREL RWR ICF FRI REZ
mortgage_reit REML MORL MORT REM
energy_equity FTXN ERX ERY XLE IYE VDE FENY DIG DUG JHME PXI FXN
exploration XOP GUSH DRIP IEO OILU PXE
oil_services OIH IEZ XES PXJ
crude USO UCO SCO BNO DBO USL OILK
gas UNG UNL BOIL KOLD DGAZ UGAZ
gold IAU GLD GLDM DGP UGL GLL DZZ SGOL IAUM BAR AAAU DGL
silver SLV AGQ ZSL SIVR DBS
gold_miners GDX NUGT DUST GDXJ JNUG JDST GDXX GDXS GDXU GOAU RING SGDM SGDJ GOEX AUMI
silver_miners SIL SILJ SLVP
uranium URA URNM URNJ URAA
broad_commodities DBC PDBC COMT GSG GSP
materials XLB UYM VAW
clean_energy ICLN QCLN PBW PBD ACES CNRG
aerospace ITA DFEN XAR PPA
innovation ARKK TARK SARK
internet FDN WEBL WEBS PNQI
megacap_tech BULZ BERZ FNGO FNGS FNGD FNGG FNGU
vol_short_term SVXY VIXY UVXY TVIX SVIX VXX
vol_mid_term ZIV VXZ VIXM
long_treasury TLT TMF TMV TTT TBF TBT UBT VGLT EDV ZROZ
intermediate_treasury IEF TYD TYO UST PST VGIT SCHR
tips TIP SCHP LTPZ
high_yield HYG JNK SJB
us_aggregate AGG BND
emerging EEM EDC EDZ EUM EEV EET VWO
developed EFA DZK EFU EFZ
europe EURL EPV IEUR VGK
china FXI MCHI GXC YINN YANG XPP FXP YXI
china_a ASHR CHAU ASHS CNXT
china_internet KWEB CWEB CQQQ
brazil EWZ BRZU UBR BZQ EWZS BRF
india INDA INDL EPI INDY INP GLIN
korea EWY KORU
mexico EWW MEXX
russia RSX RUSL ERUS RSXJ
japan EWJ EWV EZJ DXJ HEWJ DBJP
latin_america ILF LBJ
yen FXY YCS
cannabis MJ MSOS MSOX YOLO
travel FLYU OOTO
medical_devices IHI XHE
health_services IHF XHS
industry_metals XME MNM
software IGV XSW
cloud WCLD SKYY CLOU CLDL
online_retail IBUY ONLN
defense_tech SHLD
transport IYT XTN TPOR
cyber HACK CIBR
municipal HYD HYMB
robotics ROBO BOTZ UBOT
natural_gas_equity FCG
solar TAN
palladium PALL
lithium LIT
euro EUO FXE
global_energy IXC
global_tech IXN
clean_metals REMX
genomics ARKG
ark_internet ARKW
fintech ARKF
autonomous ARKQ
turkey TUR
thailand THD
italy EWI
spain EWP
argentina ARGT
gasoline UGA
precious_mix CEF GLTR DBP
long_bond BLV VCLT
low_volatility SPLV USMV
china_financial CHIX
china_health CHIH
high_beta HIBL SPHB
tech_equal QTEC
small_health PSCH
health_momentum PTH
"""
def groups():
    output = {}
    for line in FAMILIES.strip().splitlines():
        family,*codes = line.split()
        for code in codes:
            require(code not in output,"Duplicate primary exposure "+code)
            output[code] = family
    return output


GROUP = groups()
DIREXION = "https://www.direxion.com/uploads/Single-Stock-Leverage-Increase-Reminder-Press-Release.pdf"
CHANGES = {s:(day,abs(old),abs(new),mandate_history.SOURCES[src])
           for s,_,day,src,field,old,new,_ in mandate_history.events() if field=="daily_target"}
CHANGES.update({s:("2024-04-02",1.5,2.,DIREXION) for s in "TSLL NVDU MSFU GGLL AMZU AAPU".split()})


GRANITE = "https://www.sec.gov/Archives/edgar/data/1689873/000149315223042399/form497.htm"
for old_target,tickers in [(1.5,"NVDL CONL FBL AMZZ UBRL"),(1.75,"BABX GOOL AAPB"),(1.25,"AMDL PTIR")]:
    CHANGES.update({s:("2024-01-22",old_target,2.,GRANITE) for s in tickers.split()})


def multiple(row,day):
    """Absolute target proxy at rebalance, not a holdings-derived beta."""
    code = row["code"]
    if code in CHANGES:
        start,old,new,url = CHANGES[code]
        return (old if day<start else new),"dated"
    if row["objective"]:
        return abs(float(row["objective"])),"catalog"
    name = (row["name"] or "").lower()
    match = re.search(r"(?<![\w.])(\d(?:\.\d+)?)\s*x(?:\b|monthly|leveraged)",name)
    if match and 0<float(match[1])<=5:
        return float(match[1]),"name"
    if "ultrapro" in name:
        return 3.,"name"
    if ("ultra" in name and "proshares" in name) or "double short" in name or "double long" in name:
        return 2.,"name"
    return 1.,"assumed"


# Retrospective corrections. Date-only notices first affect the following decision.
STARTS = {s:"2020-02-25" for s in "IBTC IBTD IBTE IBTF IBTG IBTH IBTI IBTJ".split()}
STARTS["IBTK"] = "2020-07-14"
TREASURY = "https://www.sec.gov/Archives/edgar/data/1100663/000119312522014858/d290921d497.htm"
CLOSURES = {
    "CLDL":("2025-06-27","2025-07-24","https://www.direxion.com/press-release/direxion-closing-two-etfs"),
    "GFOF":("2024-11-08","2024-12-12","https://infomemo.theocc.com/infomemos?number=55718"),
    "FBGX":("2024-05-17","2024-06-18","https://www.ubs.com/global/en/media/display-page-ndp/en-20240618-etns.html"),
    "XBTF":("2024-01-17","2024-01-30","https://www.vaneck.com/us/en/press-releases/vaneck-announces-changes-to-etf-product-line-bitcoin-strategy-etf.pdf"),
}
MATURITY = "https://www.sec.gov/Archives/edgar/data/352960/000119312509016529/d424b2.htm"
SEC = "https://www.sec.gov/Archives/edgar/data/1100663/"
ALIASES = {
    "ACWF":("GLOF",SEC+"000119312522314775/d428535d497.htm"),
    "IRBO":("ARTY",SEC+"000119312524159938/d420147d497.htm"),
    "JKH":("IMCG",SEC+"000119312521106584/R3.htm"),
    "JKI":("IMCV",SEC+"000119312521106584/R3.htm"),
}


def eligible(code,first,prior,fill):
    if code in STARTS and first<STARTS[code]:
        return False
    if code in CLOSURES and CLOSURES[code][0]<prior:
        return False
    if code=="RJN" and fill>="2022-10-01":
        return False
    if code in ("CHIH","CHIS","PAK","CHIC","CHIX") and prior>"2024-01-19":
        return False
    return True


ALIASES.update({
    "PWC":("BMVP","https://www.sec.gov/Archives/edgar/data/1209466/000110465923073858/tm2319039d6_497k.htm"),
    "PBS":("GGME","https://www.sec.gov/Archives/edgar/data/1209466/000110465923073851/tm2319039d2_497k.htm"),
    "DEF":("POWA","https://www.sec.gov/Archives/edgar/data/1657201/000110465923073850/R2.htm"),
    "EWMC":("GRPM","https://www.sec.gov/Archives/edgar/data/1209466/000110465923073853/tm2319039d10_497k.htm"),
    "PSJ":("IGPT","https://www.sec.gov/Archives/edgar/data/1209466/000110465923073844/tm2319039d3_497.htm"),
    "PXQ":("KNCT","https://www.sec.gov/Archives/edgar/data/1209466/000110465923073842/R2.htm"),
    "FLQE":("DIEM","https://www.sec.gov/Archives/edgar/data/1655589/000174177322001961/c497k.htm"),
    "IGN":("IDGT","https://www.sec.gov/Archives/edgar/data/1100663/000119312523259397/d558410d497.htm"),
    "PLW":("GOVI","https://www.sec.gov/Archives/edgar/data/1378872/000110465923073843/tm2319039d13_497.htm"),
    "PZD":("ERTH","https://www.sec.gov/Archives/edgar/data/1209466/000119312521071781/d150159d497k.htm"),
    "DRW":("WTRE","https://www.sec.gov/Archives/edgar/data/1350487/000119312522029797/d291974d497.htm"),
})
